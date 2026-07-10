"""
cdn_detector.py
----------------
Logic phat hien CDN cho mot domain, dua tren 2 nguon tin hieu:
  1. Chuoi CNAME cua ban ghi DNS (vi du: www.example.com -> xxx.cloudfront.net)
  2. HTTP response headers (Server, Via, CF-RAY, X-Served-By, X-Cache, ...)

Ket qua cho moi domain la mot hoac nhieu CDN "khop", kem theo bang chung.
"""

import socket
import ssl
import re
from dataclasses import dataclass, field

import dns.resolver
import requests

requests.packages.urllib3.disable_warnings()

# ---------------------------------------------------------------------------
# Danh sach chu ky (signature) cua cac CDN lon.
# key = ma dinh danh noi bo, dung lam value cho checkbox tren giao dien.
# ---------------------------------------------------------------------------
CDN_SIGNATURES = {
    "cloudflare": {
        "label": "Cloudflare",
        "cname": [r"\.cloudflare\.net$", r"\.cloudflaressl\.com$"],
        "header_keys": {
            "server": [r"cloudflare"],
            "cf-ray": [r".+"],
            "cf-cache-status": [r".+"],
        },
    },
    "akamai": {
        "label": "Akamai",
        "cname": [r"\.akamai\.net$", r"\.akamaiedge\.net$", r"\.akamaihd\.net$",
                  r"\.edgesuite\.net$", r"\.edgekey\.net$"],
        "header_keys": {
            "server": [r"akamaighost", r"akamainetstorage"],
            "x-akamai-transformed": [r".+"],
        },
    },
    "fastly": {
        "label": "Fastly",
        "cname": [r"\.fastly\.net$", r"\.fastlylb\.net$"],
        "header_keys": {
            "x-served-by": [r"cache-.+-fastly"],
            "x-fastly-request-id": [r".+"],
            "via": [r"fastly"],
        },
    },
    "cloudfront": {
        "label": "Amazon CloudFront",
        "cname": [r"\.cloudfront\.net$"],
        "header_keys": {
            "x-amz-cf-id": [r".+"],
            "x-amz-cf-pop": [r".+"],
            "via": [r"cloudfront"],
        },
    },
    "google_cloud_cdn": {
        "label": "Google Cloud CDN",
        "cname": [r"\.googleusercontent\.com$", r"\.google\.com$"],
        "header_keys": {
            "server": [r"^gws$", r"google frontend", r"gse"],
            "via": [r"google"],
        },
    },
    "azure_cdn": {
        "label": "Microsoft Azure CDN",
        "cname": [r"\.azureedge\.net$", r"\.vo\.msecnd\.net$"],
        "header_keys": {
            "x-azure-ref": [r".+"],
            "server": [r"^ecs.+microsoft"],
        },
    },
    "sucuri": {
        "label": "Sucuri",
        "cname": [r"\.sucuri\.net$"],
        "header_keys": {
            "server": [r"sucuri"],
            "x-sucuri-id": [r".+"],
            "x-sucuri-cache": [r".+"],
        },
    },
    "imperva": {
        "label": "Imperva / Incapsula",
        "cname": [r"\.incapdns\.net$"],
        "header_keys": {
            "x-iinfo": [r".+"],
            "x-cdn": [r"imperva"],
        },
    },
    "stackpath": {
        "label": "StackPath (MaxCDN)",
        "cname": [r"\.stackpathdns\.com$", r"\.netdna-cdn\.com$", r"\.netdna-ssl\.com$"],
        "header_keys": {
            "server": [r"netdna"],
            "x-hw": [r".+"],
        },
    },
    "keycdn": {
        "label": "KeyCDN",
        "cname": [r"\.kxcdn\.com$"],
        "header_keys": {
            "server": [r"keycdn"],
        },
    },
    "cdn77": {
        "label": "CDN77",
        "cname": [r"\.cdn77\.org$", r"\.cdn77-ssl\.net$"],
        "header_keys": {
            "server": [r"cdn77"],
        },
    },
    "edgio_limelight": {
        "label": "Edgio / Limelight",
        "cname": [r"\.llnwd\.net$", r"\.edgecastcdn\.net$", r"\.systemcdn\.net$"],
        "header_keys": {
            "server": [r"ecacc", r"ecd"],
            "x-ec-custom-error": [r".+"],
        },
    },
    "bunnycdn": {
        "label": "BunnyCDN",
        "cname": [r"\.b-cdn\.net$"],
        "header_keys": {
            "server": [r"bunnycdn"],
        },
    },
    "netlify": {
        "label": "Netlify",
        "cname": [r"\.netlify\.app$", r"\.netlifydns\.com$"],
        "header_keys": {
            "server": [r"netlify"],
            "x-nf-request-id": [r".+"],
        },
    },
    "vercel": {
        "label": "Vercel",
        "cname": [r"\.vercel-dns\.com$", r"\.vercel\.app$"],
        "header_keys": {
            "server": [r"vercel"],
            "x-vercel-id": [r".+"],
        },
    },
    "cachefly": {
        "label": "CacheFly",
        "cname": [r"\.cachefly\.net$"],
        "header_keys": {
            "server": [r"cachefly"],
        },
    },
}

DEFAULT_TIMEOUT = 6


@dataclass
class DomainResult:
    domain: str
    resolved: bool = False
    cname_chain: list = field(default_factory=list)
    matches: list = field(default_factory=list)   # list of cdn keys matched
    evidence: dict = field(default_factory=dict)  # cdn key -> list[str] reasons
    error: str = ""

    def to_dict(self):
        return {
            "domain": self.domain,
            "resolved": self.resolved,
            "cname_chain": self.cname_chain,
            "matches": self.matches,
            "match_labels": [CDN_SIGNATURES[m]["label"] for m in self.matches if m in CDN_SIGNATURES],
            "evidence": self.evidence,
            "error": self.error,
        }


def _resolve_cname_chain(domain: str) -> list:
    """Tra ve danh sach cac ten trong chuoi CNAME (khong bao gom domain goc)."""
    chain = []
    current = domain
    resolver = dns.resolver.Resolver()
    resolver.timeout = DEFAULT_TIMEOUT
    resolver.lifetime = DEFAULT_TIMEOUT

    for _ in range(8):  # chong vong lap vo han
        try:
            answer = resolver.resolve(current, "CNAME")
            target = str(answer[0].target).rstrip(".")
            if not target or target == current:
                break
            chain.append(target)
            current = target
        except Exception:
            break
    return chain


def _fetch_headers(domain: str) -> dict:
    """Lay HTTP headers, uu tien https, fallback http. Tra ve dict lowercase-key."""
    for scheme in ("https", "http"):
        try:
            resp = requests.get(
                f"{scheme}://{domain}",
                timeout=DEFAULT_TIMEOUT,
                verify=False,
                allow_redirects=True,
                headers={"User-Agent": "Mozilla/5.0 (CDN-Scanner-Panel)"},
            )
            return {k.lower(): v for k, v in resp.headers.items()}
        except Exception:
            continue
    return {}


def detect_cdn_for_domain(domain: str, selected_cdns=None) -> DomainResult:
    """
    Quet mot domain va tra ve DomainResult.
    selected_cdns: list cac key trong CDN_SIGNATURES can kiem tra.
                   Neu None hoac rong -> kiem tra toan bo danh sach.
    """
    domain = domain.strip().lower()
    domain = re.sub(r"^https?://", "", domain).split("/")[0]
    result = DomainResult(domain=domain)

    if not domain:
        result.error = "domain rong"
        return result

    cdn_pool = selected_cdns if selected_cdns else list(CDN_SIGNATURES.keys())

    # 1) DNS resolve co ban de xac nhan domain song
    try:
        socket.setdefaulttimeout(DEFAULT_TIMEOUT)
        socket.gethostbyname(domain)
        result.resolved = True
    except Exception as e:
        result.error = f"khong resolve duoc: {e}"
        # van tiep tuc thu CNAME/headers phong khi loi tam thoi

    # 2) CNAME chain
    result.cname_chain = _resolve_cname_chain(domain)

    # 3) HTTP headers
    headers = _fetch_headers(domain)

    # 4) Doi chieu tin hieu voi tung CDN duoc chon
    for key in cdn_pool:
        sig = CDN_SIGNATURES.get(key)
        if not sig:
            continue
        reasons = []

        for cname_target in result.cname_chain:
            for pattern in sig.get("cname", []):
                if re.search(pattern, cname_target, re.IGNORECASE):
                    reasons.append(f"CNAME khop '{pattern}' -> {cname_target}")

        for header_name, patterns in sig.get("header_keys", {}).items():
            value = headers.get(header_name)
            if value:
                for pattern in patterns:
                    if re.search(pattern, value, re.IGNORECASE):
                        reasons.append(f"Header {header_name}: {value}")

        if reasons:
            result.matches.append(key)
            result.evidence[key] = reasons

    return result


def scan_domain_list(domains: list, selected_cdns=None, progress_cb=None) -> list:
    """
    Quet mot danh sach domain tuan tu.
    progress_cb(index, total, domain_result) duoc goi sau moi domain (tuy chon),
    dung de bao tien do len giao dien.
    """
    results = []
    total = len(domains)
    for idx, domain in enumerate(domains, start=1):
        res = detect_cdn_for_domain(domain, selected_cdns)
        results.append(res)
        if progress_cb:
            progress_cb(idx, total, res)
    return results
