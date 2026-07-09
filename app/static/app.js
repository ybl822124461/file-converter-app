const fileInput = document.querySelector("#fileInput");
const dropZone = document.querySelector("#dropZone");
const form = document.querySelector("#converterForm");
const targetFormat = document.querySelector("#targetFormat");
const convertButton = document.querySelector("#convertButton");
const fileSummary = document.querySelector("#fileSummary");
const previewPanel = document.querySelector("#previewPanel");
const previewImage = document.querySelector("#previewImage");
const fileName = document.querySelector("#fileName");
const sourceFormat = document.querySelector("#sourceFormat");
const removeFileButton = document.querySelector("#removeFileButton");
const result = document.querySelector("#result");
const taskStatus = document.querySelector("#taskStatus");
const downloadLink = document.querySelector("#downloadLink");
const taskDetails = document.querySelector("#taskDetails");
const taskId = document.querySelector("#taskId");
const taskTarget = document.querySelector("#taskTarget");
const taskExpiresAt = document.querySelector("#taskExpiresAt");
const message = document.querySelector("#message");

const POLL_INTERVAL_MS = 800;
const POLL_TIMEOUT_MS = 120000;

let uploadedFile = null;
let desktopApiReady = false;

window.addEventListener("pywebviewready", () => {
  desktopApiReady = true;
});

function setMessage(text, isError = false) {
  message.textContent = text;
  message.classList.toggle("error", isError);
}

function setBusy(isBusy) {
  convertButton.disabled = isBusy || !uploadedFile || !targetFormat.value;
  convertButton.textContent = isBusy ? "转换中..." : "转换";
}

function resetResult() {
  result.classList.add("hidden");
  downloadLink.classList.add("hidden");
  taskDetails.classList.add("hidden");
  downloadLink.removeAttribute("href");
  downloadLink.removeAttribute("download");
  taskStatus.textContent = "等待转换";
  taskId.textContent = "-";
  taskTarget.textContent = "-";
  taskExpiresAt.textContent = "-";
}

function resetPreview() {
  previewPanel.classList.add("hidden");
  previewImage.removeAttribute("src");
}

function resetUploadState() {
  uploadedFile = null;
  fileInput.value = "";
  fileSummary.classList.add("hidden");
  targetFormat.disabled = true;
  targetFormat.innerHTML = '<option value="">先上传文件</option>';
  convertButton.disabled = true;
  resetPreview();
  resetResult();
}

function statusText(status) {
  return {
    pending: "等待处理",
    processing: "正在转换",
    success: "转换完成",
    failed: "转换失败",
  }[status] || status;
}

function formatDateTime(value) {
  if (!value) return "-";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  return date.toLocaleString();
}

function updateTaskDetails(task) {
  taskDetails.classList.remove("hidden");
  taskId.textContent = task.id ? task.id.slice(0, 8) : "-";
  taskTarget.textContent = task.target_format ? task.target_format.toUpperCase() : "-";
  taskExpiresAt.textContent = formatDateTime(task.source?.expires_at || uploadedFile?.expires_at);
}

function setPreview(file) {
  if (!file.preview_url) {
    resetPreview();
    return;
  }

  previewImage.src = `${file.preview_url}?v=${Date.now()}`;
  previewPanel.classList.remove("hidden");
}

function isZipResult(task) {
  return task.source?.source_format === "pdf" && ["jpg", "png"].includes(task.target_format);
}

function isMergedPdfResult(task) {
  return task.source?.source_format === "images" && task.target_format === "pdf";
}

function wait(ms) {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

async function readJson(response, fallbackMessage) {
  let payload = {};
  try {
    payload = await response.json();
  } catch {
    payload = {};
  }

  if (!response.ok) {
    throw new Error(payload.detail || fallbackMessage);
  }

  return payload;
}

async function uploadFile(file) {
  resetResult();
  setMessage("正在上传...");

  const body = new FormData();
  body.append("file", file);

  const response = await fetch("/api/files/upload", {
    method: "POST",
    body,
  });
  const payload = await readJson(response, "上传失败");

  uploadedFile = payload;
  fileName.textContent = payload.original_name;
  sourceFormat.textContent = payload.source_format.toUpperCase();
  setPreview(payload);
  fileSummary.classList.remove("hidden");

  targetFormat.innerHTML = "";
  for (const format of payload.targets) {
    const option = document.createElement("option");
    option.value = format;
    option.textContent = format.toUpperCase();
    targetFormat.append(option);
  }
  targetFormat.disabled = payload.targets.length === 0;
  setBusy(false);
  setMessage(`上传完成，文件将在 ${formatDateTime(payload.expires_at)} 前可用。`);
}

async function uploadFiles(files) {
  if (files.length === 1) {
    await uploadFile(files[0]);
    return;
  }

  resetResult();
  setMessage("正在上传多个图片...");

  const body = new FormData();
  for (const file of files) {
    body.append("files", file);
  }

  const response = await fetch("/api/files/upload-batch", {
    method: "POST",
    body,
  });
  const payload = await readJson(response, "批量上传失败");

  uploadedFile = payload;
  fileName.textContent = `${files.length} 个图片`;
  sourceFormat.textContent = "IMAGES";
  setPreview(payload);
  fileSummary.classList.remove("hidden");

  targetFormat.innerHTML = "";
  for (const format of payload.targets) {
    const option = document.createElement("option");
    option.value = format;
    option.textContent = format.toUpperCase();
    targetFormat.append(option);
  }
  targetFormat.disabled = payload.targets.length === 0;
  setBusy(false);
  setMessage(`批量上传完成，文件将在 ${formatDateTime(payload.expires_at)} 前可用。`);
}

async function pollConversion(task) {
  const deadline = Date.now() + POLL_TIMEOUT_MS;

  while (Date.now() < deadline) {
    const response = await fetch(`/api/conversions/${task.id}`);
    const payload = await readJson(response, "查询任务状态失败");
    taskStatus.textContent = statusText(payload.status);
    updateTaskDetails(payload);

    if (payload.status === "success") {
      return payload;
    }
    if (payload.status === "failed") {
      throw new Error(payload.error || "转换失败");
    }

    await wait(POLL_INTERVAL_MS);
  }

  throw new Error("转换超时，请稍后重试");
}

async function convertFile() {
  if (!uploadedFile || !targetFormat.value) return;

  setBusy(true);
  resetResult();
  result.classList.remove("hidden");
  taskStatus.textContent = statusText("pending");
  setMessage("正在创建转换任务...");

  const response = await fetch("/api/conversions", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      file_id: uploadedFile.id,
      target_format: targetFormat.value,
    }),
  });
  const task = await readJson(response, "创建转换任务失败");

  taskStatus.textContent = statusText(task.status);
  updateTaskDetails(task);
  setMessage("正在转换...");

  const completedTask = await pollConversion(task);
  downloadLink.href = `/api/conversions/${completedTask.id}/download`;
  downloadLink.download = completedTask.output_name || "";
  downloadLink.classList.remove("hidden");
  if (isZipResult(completedTask)) {
    setMessage("转换完成，多页结果已打包为 ZIP。");
  } else if (isMergedPdfResult(completedTask)) {
    setMessage("合并完成，请在有效期内下载 PDF。");
  } else {
    setMessage("转换完成，请在有效期内下载结果。");
  }
}

async function removeUploadedFile() {
  if (!uploadedFile) return;

  const fileId = uploadedFile.id;
  removeFileButton.disabled = true;
  setMessage("正在移除文件...");

  try {
    const response = await fetch(`/api/files/${fileId}`, {
      method: "DELETE",
    });
    await readJson(response, "移除文件失败");
    resetUploadState();
    setMessage("文件已移除，可以重新上传。");
  } catch (error) {
    setMessage(error.message, true);
  } finally {
    removeFileButton.disabled = false;
  }
}

async function handleDownload(event) {
  if (!downloadLink.href) return;
  const downloadFile = window.pywebview?.api?.download_file;
  if (window.pywebview && !downloadFile && !desktopApiReady) {
    event.preventDefault();
    setMessage("下载组件正在初始化，请稍后再试。");
    return;
  }
  if (!downloadFile) return;

  event.preventDefault();
  setMessage("正在准备下载...");

  try {
    const result = await downloadFile(downloadLink.getAttribute("href"));
    if (result?.cancelled) {
      setMessage("已取消下载。");
      return;
    }
    if (!result?.ok) {
      throw new Error(result?.error || "下载失败");
    }
    setMessage(`文件已保存到下载目录：${result.path}`);
  } catch (error) {
    setMessage(error.message, true);
  }
}

async function handleSelectedFiles(fileList) {
  const files = Array.from(fileList || []);
  if (files.length === 0) return;

  try {
    await uploadFiles(files);
  } catch (error) {
    resetUploadState();
    setMessage(error.message, true);
  }
}

fileInput.addEventListener("change", async () => {
  await handleSelectedFiles(fileInput.files);
});

form.addEventListener("submit", async (event) => {
  event.preventDefault();
  try {
    await convertFile();
  } catch (error) {
    taskStatus.textContent = statusText("failed");
    result.classList.remove("hidden");
    setMessage(error.message, true);
  } finally {
    setBusy(false);
  }
});

targetFormat.addEventListener("change", () => setBusy(false));
removeFileButton.addEventListener("click", removeUploadedFile);
downloadLink.addEventListener("click", handleDownload);

for (const eventName of ["dragenter", "dragover"]) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.add("dragging");
  });
}

for (const eventName of ["dragleave", "drop"]) {
  dropZone.addEventListener(eventName, (event) => {
    event.preventDefault();
    dropZone.classList.remove("dragging");
  });
}

dropZone.addEventListener("drop", async (event) => {
  const files = event.dataTransfer.files;
  if (!files?.length) return;
  fileInput.files = event.dataTransfer.files;
  await handleSelectedFiles(files);
});
