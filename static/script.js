const el = (id) => document.getElementById(id);

const fileSelect = el("fileSelect");
const refreshFilesBtn = el("refreshFiles");
const cdnGrid = el("cdnGrid");
const selectAllBtn = el("selectAll");
const selectNoneBtn = el("selectNone");
const startScanBtn = el("startScan");
const progressWrap = el("progressWrap");
const progressFill = el("progressFill");
const progressLabel = el("progressLabel");
const errorBox = el("errorBox");
const resultsBody = el("resultsBody");
const resultsSummary = el("resultsSummary");
const downloadLinks = el("downloadLinks");
const globalStatus = el("globalStatus");
const fileHint = el("fileHint");

let pollTimer = null;

function setStatus(state, text) {
  globalStatus.textContent = text;
  globalStatus.className = "status-pill " + state;
}

function showError(msg) {
  errorBox.hidden = false;
  errorBox.textContent = msg;
}
function clearError() {
  errorBox.hidden = true;
  errorBox.textContent = "";
}

async function loadDomainFiles() {
  const res = await fetch("/api/domain-files");
  const data = await res.json();
  fileSelect.innerHTML = "";
  if (!data.files.length) {
    const opt = document.createElement("option");
    opt.textContent = "Không có file .txt nào trong domains/";
    opt.disabled = true;
    fileSelect.appendChild(opt);
    fileHint.textContent = "Đặt file .txt vào thư mục domains/ rồi bấm nút làm mới.";
    return;
  }
  data.files.forEach((f) => {
    const opt = document.createElement("option");
    opt.value = f;
    opt.textContent = f;
    fileSelect.appendChild(opt);
  });
  fileHint.textContent = `${data.files.length} file tìm thấy.`;
}

async function loadCdnList() {
  const res = await fetch("/api/cdn-list");
  const data = await res.json();
  cdnGrid.innerHTML = "";
  data.cdns.forEach((cdn) => {
    const wrap = document.createElement("label");
    wrap.className = "cdn-item";
    wrap.innerHTML = `<input type="checkbox" value="${cdn.key}"> ${cdn.label}`;
    cdnGrid.appendChild(wrap);
  });
}

function getSelectedCdns() {
  return Array.from(cdnGrid.querySelectorAll("input[type=checkbox]:checked")).map(
    (i) => i.value
  );
}

selectAllBtn.addEventListener("click", () => {
  cdnGrid.querySelectorAll("input[type=checkbox]").forEach((i) => (i.checked = true));
});
selectNoneBtn.addEventListener("click", () => {
  cdnGrid.querySelectorAll("input[type=checkbox]").forEach((i) => (i.checked = false));
});
refreshFilesBtn.addEventListener("click", loadDomainFiles);

function renderResults(results) {
  resultsBody.innerHTML = "";
  let foundCount = 0;

  results.forEach((r) => {
    const tr = document.createElement("tr");

    const tdDomain = document.createElement("td");
    tdDomain.textContent = r.domain;
    tr.appendChild(tdDomain);

    const tdResolve = document.createElement("td");
    tdResolve.innerHTML = r.resolved
      ? '<span class="resolve-ok">OK</span>'
      : `<span class="resolve-fail">FAIL</span>`;
    tr.appendChild(tdResolve);

    const tdMatches = document.createElement("td");
    if (r.match_labels && r.match_labels.length) {
      foundCount++;
      tdMatches.innerHTML = r.match_labels
        .map((label) => `<span class="tag">${label}</span>`)
        .join("");
    } else {
      tdMatches.innerHTML = '<span class="tag-none">— không phát hiện —</span>';
    }
    tr.appendChild(tdMatches);

    const tdChain = document.createElement("td");
    tdChain.className = "cname-chain";
    tdChain.textContent = r.cname_chain && r.cname_chain.length ? r.cname_chain.join(" → ") : "—";
    tr.appendChild(tdChain);

    resultsBody.appendChild(tr);
  });

  resultsSummary.textContent = `${results.length} domain đã quét — ${foundCount} domain phát hiện CDN`;
}

function renderDownloadLinks(jsonFile, csvFile) {
  downloadLinks.innerHTML = "";
  if (jsonFile) {
    const a = document.createElement("a");
    a.href = `/api/results/${jsonFile}`;
    a.textContent = "Tải JSON";
    downloadLinks.appendChild(a);
  }
  if (csvFile) {
    const a = document.createElement("a");
    a.href = `/api/results/${csvFile}`;
    a.textContent = "Tải CSV";
    downloadLinks.appendChild(a);
  }
}

async function pollStatus(jobId) {
  const res = await fetch(`/api/scan/${jobId}/status`);
  const data = await res.json();

  if (data.error) {
    clearInterval(pollTimer);
    showError(data.error);
    setStatus("error", "LỖI");
    startScanBtn.disabled = false;
    return;
  }

  progressWrap.hidden = false;
  const pct = data.total ? Math.round((data.progress / data.total) * 100) : 0;
  progressFill.style.width = pct + "%";
  progressLabel.textContent = `${data.progress} / ${data.total}`;

  if (data.status === "done") {
    clearInterval(pollTimer);
    setStatus("done", "HOÀN TẤT");
    startScanBtn.disabled = false;
    renderResults(data.results);
    renderDownloadLinks(data.json_file, data.csv_file);
  }
}

startScanBtn.addEventListener("click", async () => {
  clearError();
  const filename = fileSelect.value;
  if (!filename) {
    showError("Vui lòng chọn một file .txt trước khi quét.");
    return;
  }

  startScanBtn.disabled = true;
  setStatus("running", "ĐANG QUÉT");
  progressWrap.hidden = false;
  progressFill.style.width = "0%";
  progressLabel.textContent = "0 / 0";
  resultsBody.innerHTML = "";
  resultsSummary.textContent = "Đang quét...";
  downloadLinks.innerHTML = "";

  try {
    const res = await fetch("/api/scan", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ filename, cdns: getSelectedCdns() }),
    });
    const data = await res.json();
    if (data.error) {
      showError(data.error);
      setStatus("error", "LỖI");
      startScanBtn.disabled = false;
      return;
    }
    pollTimer = setInterval(() => pollStatus(data.job_id), 900);
  } catch (e) {
    showError("Không thể kết nối tới server: " + e.message);
    setStatus("error", "LỖI");
    startScanBtn.disabled = false;
  }
});

async function loadLatestResults() {
  try {
    const res = await fetch("/api/results");
    const data = await res.json();
    const jsonFiles = data.files.filter((f) => f.toLowerCase().endsWith(".json")).sort();
    if (!jsonFiles.length) {
      resultsSummary.textContent = "Chưa có dữ liệu";
      return;
    }
    const latestJson = jsonFiles[jsonFiles.length - 1];
    const latestCsv = latestJson.replace(/\.json$/i, ".csv");

    const contentRes = await fetch(`/api/results/${latestJson}`);
    const results = await contentRes.json();

    renderResults(results);
    renderDownloadLinks(latestJson, jsonFiles.length ? latestCsv : null);
    resultsSummary.textContent += " (kết quả lần quét gần nhất, tải lại từ server)";
    setStatus("done", "HOÀN TẤT");
  } catch (e) {
    // Chua co ket qua nao hoac loi doc file - bo qua, giu trang thai mac dinh
    console.warn("Không tải được kết quả gần nhất:", e);
  }
}

loadDomainFiles();
loadCdnList();
loadLatestResults();
setStatus("", "SẴN SÀNG");
