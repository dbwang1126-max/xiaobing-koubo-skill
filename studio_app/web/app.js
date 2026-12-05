/* 小柄口播免费精修工作台 — 前端交互逻辑 */
"use strict";

const ST = {
  videoPath: "",
  refImagePath: "",
  bgmPath: "",
  pollingTimer: null,
};

const $ = (id) => document.getElementById(id);
const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

function toast(msg, ms = 3200) {
  const el = $("toast");
  el.textContent = msg;
  el.classList.remove("hidden");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => el.classList.add("hidden"), ms);
}

async function uploadFile(file, kind) {
  const res = await fetch(`/api/upload?kind=${encodeURIComponent(kind)}`, {
    method: "POST",
    headers: { "X-File-Name": encodeURIComponent(file.name) },
    body: file,
  });
  return await res.json();
}

/* ---------------- 1. 硬件 + 素材双体检 ---------------- */
async function loadDoctor(videoPath = "") {
  const url = videoPath ? `/api/doctor?video=${encodeURIComponent(videoPath)}` : "/api/doctor";
  const res = await (await fetch(url, { cache: "no-store" })).json();
  if (!res.ok) {
    toast("体检失败: " + (res.error || "未知错误"));
    return;
  }

  const tier = res.tier || {};
  $("tierBadge").textContent = `${tier.tier || "?"} · ${tier.title || ""} (${tier.score || 0}分)`;
  $("doctorSummary").textContent = tier.summary || "";

  const gpu = res.gpu || {};
  const ff = res.ffmpeg || {};
  const bc = res.nvidia_broadcast || {};
  $("hwGrid").innerHTML = [
    ["系统与处理器", `${res.system?.os || ""} (${res.system?.arch || ""}) · ${res.system?.cpu_count || 1} 核`],
    ["显卡与显存", `${gpu.name || "未知"} (${gpu.vram_gb || 0} GB)`],
    ["FFmpeg 硬件加速", ff.installed ? `✅ 就绪 · 推荐 ${ff.recommended_encoder}` : "❌ 缺 FFmpeg（见文档一键装）"],
    ["RTX Broadcast 2.3+", bc.mcp_supported ? `✅ v${bc.version} 满血就绪` : (gpu.is_rtx ? "⚠️ 可免费装 2.3+ 解锁眼神矫正" : "自动走全平台免费平替链")],
  ].map(([k, v]) => `<div class="hw-item"><div class="hw-k">${esc(k)}</div><div class="hw-v">${esc(v)}</div></div>`).join("");

  const statusTag = {
    native: `<span class="badge b-green">满血可用</span>`,
    alt_ready: `<span class="badge b-cyan">平替可用</span>`,
    hardware_limited: `<span class="badge b-amber">硬件受限 · 有建议</span>`,
    missing_dep: `<span class="badge b-rose">缺 FFmpeg</span>`,
  };
  $("capList").innerHTML = (res.capabilities || []).map((c) => `
    <div class="cap-item">
      <div class="cap-top">
        <span class="cap-name">[${esc(c.group)}] ${esc(c.name)}</span>
        ${statusTag[c.status] || ""}
      </div>
      <div class="cap-eng">方案：${esc(c.engine)}</div>
      ${c.status !== "native" ? `<div class="cap-fb">💡 ${esc(c.fallback)}</div>` : ""}
    </div>
  `).join("");

  // 若包含原片诊断，自动回填推荐参数
  if (res.video_diagnosis) {
    const vd = res.video_diagnosis;
    const box = $("videoDiagBox");
    box.classList.remove("hidden");
    if (vd.error) {
      box.innerHTML = `<strong style="color:var(--rose)">原片诊断失败：</strong>${esc(vd.error)}`;
    } else {
      const m = vd.meta || {};
      const vm = vd.visual_metrics || {};
      const am = vd.audio_metrics || {};
      box.innerHTML = `
        <div><strong>✅ 原片体检完成：</strong>${esc(m.filename)} · ${m.width}×${m.height} · ${m.avg_fps}fps${m.is_vfr ? " (⚠️可变帧率)" : ""} · ${m.duration_sec}秒 · ${m.size_mb}MB</div>
        <div class="muted" style="margin-top:4px;">
          ${vm.avg_brightness_255 !== undefined ? `亮度 ${vm.avg_brightness_255}/255 · 偏暖 ${vm.warm_bias_r_minus_b > 0 ? "+" : ""}${vm.warm_bias_r_minus_b}` : ""}
          ${am.speech_level_dbfs !== undefined ? ` | 人声 ${am.speech_level_dbfs}dBFS · 底噪 ${am.noise_floor_dbfs}dBFS · 前60s长停顿 ${am.long_pauses_first_60s} 处` : ""}
        </div>
        <ul>${(vd.issues || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul>
      `;
      const rec = vd.recommendations || {};
      $("optUpscale4k").checked = !!rec.upscale_4k;
      if (rec.lighting_mode && $("optLighting").querySelector(`option[value="${rec.lighting_mode}"]`)) {
        $("optLighting").value = rec.lighting_mode;
      }
      if (rec.color_preset && $("optColorPreset").querySelector(`option[value="${rec.color_preset}"]`)) {
        $("optColorPreset").value = rec.color_preset;
      }
      $("optTrimSilences").checked = !!rec.trim_silences;
      $("optStudioVoice").checked = rec.studio_voice !== false;
      $("btnPreviewAb").disabled = false;
      $("btnRunFull").disabled = false;
      toast("原片诊断完成，已为你自动勾好推荐参数！");
    }
  }
}

/* ---------------- 2. 读取表单配置 ---------------- */
function collectOptions() {
  return {
    upscale_4k: $("optUpscale4k").checked,
    target_fps: Number($("optTargetFps").value || 0),
    lighting_mode: $("optLighting").value,
    color_preset: $("optColorPreset").value,
    reference_image: ST.refImagePath,
    color_strength: Number($("optColorStrength").value) / 100.0,
    beauty_protect: $("optBeautyProtect").checked,
    studio_voice: $("optStudioVoice").checked,
    enable_dereverb: true,
    denoise_strength: 0.62,
    voice_warmth: $("optVoiceWarmth").value,
    soft_tail_protect: $("optSoftTail").checked,
    trim_silences: $("optTrimSilences").checked,
    speed: Number($("optSpeed").value || 1.0),
    bgm_path: $("bgmPathInput").value.trim(),
    bgm_rel_db: Number($("optBgmDb").value || -18),
    target_lufs: Number($("optTargetLufs").value || -12),
  };
}

/* ---------------- 3. 异步任务提交与进度轮询 ---------------- */
async function startTask(endpoint) {
  const vpath = $("videoPathInput").value.trim() || ST.videoPath;
  if (!vpath) return toast("请先拖入或粘贴一段口播原视频！");
  ST.videoPath = vpath;

  $("btnPreviewAb").disabled = true;
  $("btnRunFull").disabled = true;
  $("progressBox").classList.remove("hidden");
  $("resultSummaryBox").classList.add("hidden");
  $("progressPct").textContent = "2%";
  $("progressFill").style.width = "2%";
  $("progressMsg").textContent = "正在提交任务...";

  const res = await (await fetch(endpoint, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ video_path: vpath, options: collectOptions() }),
  })).json();

  if (!res.ok) {
    toast("启动失败: " + (res.error || "未知错误"));
    $("btnPreviewAb").disabled = false;
    $("btnRunFull").disabled = false;
    return;
  }

  pollJob(res.job_id);
}

function pollJob(jobId) {
  clearInterval(ST.pollingTimer);
  ST.pollingTimer = setInterval(async () => {
    try {
      const data = await (await fetch(`/api/job?id=${encodeURIComponent(jobId)}`, { cache: "no-store" })).json();
      if (!data.ok) return;
      const job = data.job;
      $("progressPct").textContent = `${job.progress}%`;
      $("progressFill").style.width = `${job.progress}%`;
      $("progressMsg").textContent = job.message || "";

      if (job.status === "done") {
        clearInterval(ST.pollingTimer);
        $("btnPreviewAb").disabled = false;
        $("btnRunFull").disabled = false;
        const r = job.result || {};
        if (r.media_url) {
          playVideoUrl(r.media_url);
        }
        const box = $("resultSummaryBox");
        box.classList.remove("hidden");
        const vs = r.voice_stats ? ` · 口型同步误差 ${r.voice_stats.post_lag_ms >= 0 ? "+" : ""}${r.voice_stats.post_lag_ms}ms` : "";
        const ms = r.master_stats ? ` · 成品响度 ${r.master_stats.final_lufs} LUFS (TP ${r.master_stats.final_true_peak_dbfs} dBFS)` : "";
        const om = r.output_meta ? ` · 输出 ${r.output_meta.width}×${r.output_meta.height} @ ${r.output_meta.avg_fps}fps (${r.output_meta.size_mb}MB)` : "";
        box.innerHTML = `
          <div><strong>🎉 ${job.kind === "preview-ab" ? "10 秒前后分屏对比样片就绪！" : "全片本地精修导出成功！"}</strong></div>
          <div style="margin-top:5px;">编码器：${esc(r.encoder || "")}${esc(om)}${esc(vs)}${esc(ms)}</div>
          <div class="muted" style="margin-top:4px;">保存位置：${esc(r.output_path || "")}</div>
        `;
        loadOutputs();
        toast("🎉 渲染完成，已在右侧加载播放！");
      } else if (job.status === "error") {
        clearInterval(ST.pollingTimer);
        $("btnPreviewAb").disabled = false;
        $("btnRunFull").disabled = false;
        toast("处理失败：" + (job.error || "请查看日志"), 5000);
      }
    } catch (e) {
      // ignore transient
    }
  }, 700);
}

function playVideoUrl(url) {
  $("playerEmpty").classList.add("hidden");
  const v = $("previewPlayer");
  v.classList.remove("hidden");
  v.src = url + "?t=" + Date.now();
  v.load();
}
window.playVideoUrl = playVideoUrl;

async function loadOutputs() {
  const data = await (await fetch("/api/outputs", { cache: "no-store" })).json();
  const files = data.files || [];
  if (!files.length) {
    $("outputsList").innerHTML = `<div class="muted">暂无导出文件</div>`;
    return;
  }
  $("outputsList").innerHTML = files.map((f) => `
    <div class="out-row">
      <div class="out-name" title="${esc(f.path)}">🎬 ${esc(f.name)} <span class="muted">(${f.size_mb}MB)</span></div>
      <div style="display:flex;gap:6px;flex-shrink:0;">
        <button class="btn btn-ghost btn-xs" onclick="playVideoUrl('${esc(f.url)}')">▶ 播放</button>
        <a class="btn btn-ghost btn-xs" href="${esc(f.url)}" download="${esc(f.name)}">⬇</a>
      </div>
    </div>
  `).join("");
}

/* ---------------- 4. 拖拽与事件绑定 ---------------- */
function bindDropzone(el, inputEl, onFile) {
  el.addEventListener("click", () => inputEl.click());
  inputEl.addEventListener("change", () => { if (inputEl.files[0]) onFile(inputEl.files[0]); });
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("dragover"); });
  el.addEventListener("dragleave", () => el.classList.remove("dragover"));
  el.addEventListener("drop", (e) => {
    e.preventDefault();
    el.classList.remove("dragover");
    if (e.dataTransfer.files[0]) onFile(e.dataTransfer.files[0]);
  });
}

document.addEventListener("DOMContentLoaded", () => {
  $("btnRediagnose").addEventListener("click", () => { toast("正在重新体检电脑..."); loadDoctor($("videoPathInput").value.trim()); });
  $("btnToggleCaps").addEventListener("click", () => $("capList").classList.toggle("hidden"));
  $("btnRefreshOutputs").addEventListener("click", loadOutputs);

  // 视频上传 / 粘贴路径
  bindDropzone($("videoDropzone"), $("videoFileInput"), async (file) => {
    $("videoDropHint").textContent = `⏳ 正在载入本地原片 ${file.name} (${(file.size / 1048576).toFixed(1)} MB)...`;
    const res = await uploadFile(file, "video");
    if (res.ok) {
      ST.videoPath = res.path;
      $("videoPathInput").value = res.path;
      $("videoDropHint").textContent = `✅ 已载入：${file.name} (${res.size_mb} MB)`;
      loadDoctor(res.path);
    } else {
      toast("载入失败: " + res.error);
    }
  });

  $("btnDiagnoseVideo").addEventListener("click", () => {
    const p = $("videoPathInput").value.trim();
    if (!p) return toast("请先粘贴本地视频路径或拖拽视频");
    ST.videoPath = p;
    loadDoctor(p);
  });

  // 发图仿色参考图
  bindDropzone($("refDropzone"), $("refFileInput"), async (file) => {
    const res = await uploadFile(file, "ref");
    if (res.ok) {
      ST.refImagePath = res.path;
      $("refThumb").src = res.url;
      $("refThumb").classList.remove("hidden");
      $("refDropText").textContent = `✅ 已载入参考色调图：${file.name}（自动覆盖通用预设）`;
      $("btnClearRef").classList.remove("hidden");
      toast("已载入仿色参考图！");
    }
  });
  $("btnClearRef").addEventListener("click", (e) => {
    e.stopPropagation();
    ST.refImagePath = "";
    $("refThumb").classList.add("hidden");
    $("refDropText").textContent = "点击或拖入一张电影剧照 / 博主截图作为色调参考图（带肤色保护，人脸不发绿）";
    $("btnClearRef").classList.add("hidden");
  });
  $("optColorStrength").addEventListener("input", (e) => { $("colorStrengthVal").textContent = `${e.target.value}%`; });

  // BGM 配乐
  $("btnPickBgm").addEventListener("click", () => $("bgmFileInput").click());
  $("bgmFileInput").addEventListener("change", async () => {
    const file = $("bgmFileInput").files[0];
    if (!file) return;
    const res = await uploadFile(file, "bgm");
    if (res.ok) {
      ST.bgmPath = res.path;
      $("bgmPathInput").value = res.path;
      $("btnClearBgm").classList.remove("hidden");
      toast(`已载入配乐：${file.name}`);
    }
  });
  $("btnClearBgm").addEventListener("click", () => {
    ST.bgmPath = "";
    $("bgmPathInput").value = "";
    $("btnClearBgm").classList.add("hidden");
  });
  $("optBgmDb").addEventListener("input", (e) => { $("bgmDbVal").textContent = `${e.target.value} dB`; });

  // 渲染按钮
  $("btnPreviewAb").addEventListener("click", () => startTask("/api/preview-ab"));
  $("btnRunFull").addEventListener("click", () => startTask("/api/run"));

  // 初始化
  loadDoctor();
  loadOutputs();
});
