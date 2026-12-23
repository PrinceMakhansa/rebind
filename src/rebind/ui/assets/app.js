(() => {
  "use strict";

  const OP_LABELS = {
    pdf2docx: "To Word",
    compress: "Compress",
    split: "Split",
    rotate: "Rotate",
    pdf2img: "To Images",
    merge: "Merge PDFs",
    docx2pdf: "Convert to PDF",
    img2pdf: "Images to PDF",
  };

  const state = {
    files: [],
    mode: "empty",
    operations: [],
    activeOp: null,
    busy: false,
    lastResult: null,
    settings: null,
    options: {
      compressPreset: "balanced",
      splitMode: "extract",
      splitPages: "",
      rotateAngle: 90,
      rotatePages: "",
      imgFormat: "png",
      imgDpi: 150,
      imgPages: "",
      imgPageSize: "fit",
    },
  };

  const $ = (id) => document.getElementById(id);

  function formatBytes(bytes) {
    if (!Number.isFinite(bytes)) return "0 B";
    let v = bytes;
    const units = ["B", "KB", "MB", "GB"];
    let idx = 0;
    while (v >= 1024 && idx < units.length - 1) {
      v /= 1024;
      idx += 1;
    }
    return idx === 0 ? `${Math.round(v)} B` : `${v.toFixed(1)} ${units[idx]}`;
  }

  function api() {
    return window.pywebview && window.pywebview.api;
  }

  function showError(message, hint) {
    $("error-message").textContent = message || "Conversion failed.";
    $("error-hint").textContent = hint || "";
    $("error-hint").classList.toggle("hidden", !hint);
    $("error-banner").classList.remove("hidden");
  }

  function clearError() {
    $("error-banner").classList.add("hidden");
  }

  function clearResult() {
    state.lastResult = null;
    $("result-panel").classList.add("hidden");
  }

  function setBusy(busy, label = "") {
    state.busy = busy;
    $("btn-run").disabled = busy || !state.activeOp;
    $("btn-add-top").disabled = busy;
    $("btn-clear-top").disabled = busy;
    $("progress-track").classList.toggle("hidden", !busy);
    if (!busy) {
      $("progress-fill").style.width = "0%";
    }
    $("status-text").textContent = label;
  }

  async function addPaths(newPaths) {
    if (!newPaths || !newPaths.length || state.busy) return;
    clearError();
    clearResult();
    const combined = [...state.files.map((f) => f.path), ...newPaths];
    const info = await api().inspect_files(combined);
    applyInspection(info);
  }

  async function removeFileAt(index) {
    if (state.busy) return;
    clearError();
    clearResult();
    const next = state.files.filter((_, i) => i !== index).map((f) => f.path);
    if (!next.length) {
      resetQueue();
      return;
    }
    const info = await api().inspect_files(next);
    applyInspection(info);
  }

  function moveFile(index, delta) {
    if (state.busy) return;
    const target = index + delta;
    if (target < 0 || target >= state.files.length) return;
    clearResult();
    const copy = [...state.files];
    const [item] = copy.splice(index, 1);
    copy.splice(target, 0, item);
    state.files = copy;
    renderFileList();
  }

  function resetQueue() {
    state.files = [];
    state.mode = "empty";
    state.operations = [];
    state.activeOp = null;
    clearError();
    clearResult();
    setBusy(false, "");
    render();
  }

  function applyInspection(info) {
    state.files = info.files || [];
    state.mode = info.mode || "empty";
    state.operations = info.operations || [];
    if (!state.operations.includes(state.activeOp)) {
      state.activeOp = state.operations[0] || null;
    }
    render();
  }

  function render() {
    const hasFiles = state.files.length > 0;
    $("empty-state").classList.toggle("hidden", hasFiles);
    $("active-state").classList.toggle("hidden", !hasFiles);
    $("action-bar").classList.toggle("hidden", !hasFiles);
    $("btn-add-top").classList.toggle("hidden", !hasFiles);
    $("btn-clear-top").classList.toggle("hidden", !hasFiles);

    if (!hasFiles) return;

    const totalSize = state.files.reduce((acc, f) => acc + (f.size_bytes || 0), 0);
    const countLabel = `${state.files.length} file${state.files.length === 1 ? "" : "s"}`;
    $("queue-summary").textContent = `${countLabel} · ${formatBytes(totalSize)}`;

    renderFileList();
    renderOperations();
    updateRunButton();
  }

  function renderFileList() {
    const list = $("file-list");
    list.innerHTML = "";
    const reorderable = state.mode === "multi_pdf" || (state.mode === "images" && state.files.length > 1);

    state.files.forEach((file, idx) => {
      const li = document.createElement("li");
      li.className = "file-row";

      const info = document.createElement("div");
      info.className = "file-info";

      const name = document.createElement("div");
      name.className = "file-name";
      name.textContent = file.name;
      name.title = file.path;

      const meta = document.createElement("div");
      meta.className = "file-meta";
      const parts = [formatBytes(file.size_bytes)];
      if (file.kind === "pdf") {
        parts.push(file.page_count != null ? `${file.page_count} ${file.page_count === 1 ? "page" : "pages"}` : "locked or unreadable");
      } else {
        parts.push(file.ext.replace(".", "").toUpperCase());
      }
      meta.textContent = parts.join(" · ");

      info.appendChild(name);
      info.appendChild(meta);

      const actions = document.createElement("div");
      actions.className = "file-actions";

      if (reorderable) {
        const up = document.createElement("button");
        up.type = "button";
        up.className = "btn btn-ghost btn-xs";
        up.textContent = "↑";
        up.title = "Move up";
        up.disabled = idx === 0;
        up.addEventListener("click", () => moveFile(idx, -1));

        const down = document.createElement("button");
        down.type = "button";
        down.className = "btn btn-ghost btn-xs";
        down.textContent = "↓";
        down.title = "Move down";
        down.disabled = idx === state.files.length - 1;
        down.addEventListener("click", () => moveFile(idx, 1));

        actions.appendChild(up);
        actions.appendChild(down);
      }

      const remove = document.createElement("button");
      remove.type = "button";
      remove.className = "btn btn-ghost btn-xs";
      remove.textContent = "×";
      remove.title = "Remove";
      remove.addEventListener("click", () => removeFileAt(idx));
      actions.appendChild(remove);

      li.appendChild(info);
      li.appendChild(actions);
      list.appendChild(li);
    });
  }

  function renderOperations() {
    const tabs = $("op-tabs");
    const opts = $("op-options");
    tabs.innerHTML = "";
    opts.innerHTML = "";

    if (state.mode === "mixed") {
      tabs.classList.add("hidden");
      const p = document.createElement("p");
      p.className = "option-note";
      p.textContent = "Mixed file types queued. Keep one file type per job (PDFs, Word documents, or images).";
      opts.appendChild(p);
      return;
    }
    if (state.mode === "unsupported") {
      tabs.classList.add("hidden");
      const p = document.createElement("p");
      p.className = "option-note";
      p.textContent = "One or more queued files are not supported. Remove them to continue.";
      opts.appendChild(p);
      return;
    }

    tabs.classList.remove("hidden");
    state.operations.forEach((op) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.role = "tab";
      btn.className = `tab${state.activeOp === op ? " active" : ""}`;
      btn.textContent = OP_LABELS[op] || op;
      btn.addEventListener("click", () => {
        if (state.busy) return;
        state.activeOp = op;
        clearError();
        clearResult();
        renderOperations();
        updateRunButton();
      });
      tabs.appendChild(btn);
    });

    renderActiveOptions(opts);
  }

  function makeSegmented(items, currentValue, onChange) {
    const wrap = document.createElement("div");
    wrap.className = "segmented";
    items.forEach(({ value, label }) => {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = `seg-btn${currentValue === value ? " active" : ""}`;
      btn.textContent = label;
      btn.addEventListener("click", () => {
        onChange(value);
        renderOperations();
      });
      wrap.appendChild(btn);
    });
    return wrap;
  }

  function renderActiveOptions(container) {
    const op = state.activeOp;
    const o = state.options;

    if (op === "pdf2docx") {
      const engine = (state.settings && state.settings.pdf_to_docx_engine) || "fast";
      const p = document.createElement("p");
      p.className = "option-note";
      p.textContent =
        engine === "word"
          ? "Using Microsoft Word COM engine (change in Settings)."
          : "Using fast local pdf2docx engine (change in Settings).";
      container.appendChild(p);
      return;
    }

    if (op === "docx2pdf") {
      const p = document.createElement("p");
      p.className = "option-note";
      p.textContent = `Converts ${state.files.length} Word document${state.files.length === 1 ? "" : "s"} to PDF via Microsoft Word (or LibreOffice fallback).`;
      container.appendChild(p);
      return;
    }

    if (op === "merge") {
      const p = document.createElement("p");
      p.className = "option-note";
      p.textContent = "PDFs are combined in the order listed above. Use the arrows to reorder.";
      container.appendChild(p);
      return;
    }

    if (op === "compress") {
      const group = document.createElement("div");
      group.className = "option-group";
      const label = document.createElement("label");
      label.textContent = "Compression preset";
      group.appendChild(label);
      group.appendChild(
        makeSegmented(
          [
            { value: "light", label: "Light (Lossless)" },
            { value: "balanced", label: "Balanced" },
            { value: "max", label: "Max" },
          ],
          o.compressPreset,
          (v) => {
            o.compressPreset = v;
          }
        )
      );
      container.appendChild(group);
      return;
    }

    if (op === "split") {
      const row = document.createElement("div");
      row.className = "option-row";

      const modeGroup = document.createElement("div");
      modeGroup.className = "option-group";
      const modeLbl = document.createElement("label");
      modeLbl.textContent = "Mode";
      modeGroup.appendChild(modeLbl);
      modeGroup.appendChild(
        makeSegmented(
          [
            { value: "extract", label: "Extract range" },
            { value: "burst", label: "Split every page" },
          ],
          o.splitMode,
          (v) => {
            o.splitMode = v;
          }
        )
      );
      row.appendChild(modeGroup);

      if (o.splitMode === "extract") {
        const rangeGroup = document.createElement("div");
        rangeGroup.className = "option-group";
        const rangeLbl = document.createElement("label");
        rangeLbl.textContent = "Pages";
        const input = document.createElement("input");
        input.type = "text";
        input.className = "input mono";
        input.placeholder = "e.g. 1-3, 5, 8-end";
        input.value = o.splitPages;
        input.addEventListener("input", (e) => {
          o.splitPages = e.target.value;
        });
        rangeGroup.appendChild(rangeLbl);
        rangeGroup.appendChild(input);
        row.appendChild(rangeGroup);
      }

      container.appendChild(row);
      return;
    }

    if (op === "rotate") {
      const row = document.createElement("div");
      row.className = "option-row";

      const angleGroup = document.createElement("div");
      angleGroup.className = "option-group";
      const angleLbl = document.createElement("label");
      angleLbl.textContent = "Clockwise angle";
      angleGroup.appendChild(angleLbl);
      angleGroup.appendChild(
        makeSegmented(
          [
            { value: 90, label: "90°" },
            { value: 180, label: "180°" },
            { value: 270, label: "270°" },
          ],
          o.rotateAngle,
          (v) => {
            o.rotateAngle = v;
          }
        )
      );

      const pagesGroup = document.createElement("div");
      pagesGroup.className = "option-group";
      const pagesLbl = document.createElement("label");
      pagesLbl.textContent = "Pages (optional)";
      const input = document.createElement("input");
      input.type = "text";
      input.className = "input mono";
      input.placeholder = "All pages";
      input.value = o.rotatePages;
      input.addEventListener("input", (e) => {
        o.rotatePages = e.target.value;
      });
      pagesGroup.appendChild(pagesLbl);
      pagesGroup.appendChild(input);

      row.appendChild(angleGroup);
      row.appendChild(pagesGroup);
      container.appendChild(row);
      return;
    }

    if (op === "pdf2img") {
      const row = document.createElement("div");
      row.className = "option-row";

      const fmtGroup = document.createElement("div");
      fmtGroup.className = "option-group";
      const fmtLbl = document.createElement("label");
      fmtLbl.textContent = "Format";
      fmtGroup.appendChild(fmtLbl);
      fmtGroup.appendChild(
        makeSegmented(
          [
            { value: "png", label: "PNG" },
            { value: "jpg", label: "JPG" },
          ],
          o.imgFormat,
          (v) => {
            o.imgFormat = v;
          }
        )
      );

      const dpiGroup = document.createElement("div");
      dpiGroup.className = "option-group";
      const dpiLbl = document.createElement("label");
      dpiLbl.textContent = "Resolution";
      dpiGroup.appendChild(dpiLbl);
      dpiGroup.appendChild(
        makeSegmented(
          [
            { value: 150, label: "150 DPI" },
            { value: 300, label: "300 DPI" },
          ],
          o.imgDpi,
          (v) => {
            o.imgDpi = v;
          }
        )
      );

      const pagesGroup = document.createElement("div");
      pagesGroup.className = "option-group";
      const pagesLbl = document.createElement("label");
      pagesLbl.textContent = "Pages (optional)";
      const input = document.createElement("input");
      input.type = "text";
      input.className = "input mono";
      input.placeholder = "All pages";
      input.value = o.imgPages;
      input.addEventListener("input", (e) => {
        o.imgPages = e.target.value;
      });
      pagesGroup.appendChild(pagesLbl);
      pagesGroup.appendChild(input);

      row.appendChild(fmtGroup);
      row.appendChild(dpiGroup);
      row.appendChild(pagesGroup);
      container.appendChild(row);
      return;
    }

    if (op === "img2pdf") {
      const group = document.createElement("div");
      group.className = "option-group";
      const label = document.createElement("label");
      label.textContent = "Page sizing";
      group.appendChild(label);
      group.appendChild(
        makeSegmented(
          [
            { value: "fit", label: "Fit to image" },
            { value: "a4", label: "A4 (auto-orient)" },
          ],
          o.imgPageSize,
          (v) => {
            o.imgPageSize = v;
          }
        )
      );
      container.appendChild(group);
    }
  }

  function updateRunButton() {
    const btn = $("btn-run");
    const op = state.activeOp;
    btn.disabled = state.busy || !op;
    if (!op) {
      btn.textContent = "Convert";
      return;
    }
    if (op === "merge") {
      btn.textContent = `Merge ${state.files.length} PDFs`;
    } else if (op === "img2pdf") {
      btn.textContent = `Create PDF (${state.files.length})`;
    } else if (op === "docx2pdf" && state.files.length > 1) {
      btn.textContent = `Convert ${state.files.length} files`;
    } else {
      btn.textContent = OP_LABELS[op] || "Convert";
    }
  }

  function buildPayload() {
    const op = state.activeOp;
    const o = state.options;
    const options = {};

    if (op === "compress") options.preset = o.compressPreset;
    if (op === "split") {
      options.mode = o.splitMode;
      if (o.splitMode === "extract") options.pages = o.splitPages.trim();
    }
    if (op === "rotate") {
      options.angle = o.rotateAngle;
      if (o.rotatePages.trim()) options.pages = o.rotatePages.trim();
    }
    if (op === "pdf2img") {
      options.format = o.imgFormat;
      options.dpi = o.imgDpi;
      if (o.imgPages.trim()) options.pages = o.imgPages.trim();
    }
    if (op === "img2pdf") options.page_size = o.imgPageSize;

    return {
      operation: op,
      inputs: state.files.map((f) => f.path),
      options,
    };
  }

  async function runCurrentJob() {
    if (state.busy || !state.activeOp) return;
    clearError();
    clearResult();
    setBusy(true, "Starting...");
    const resp = await api().start_job(buildPayload());
    if (!resp || !resp.started) {
      setBusy(false, "");
      showError((resp && resp.message) || "Could not start conversion.");
    }
  }

  // Callbacks pushed from Python worker
  window.__rebindAddFiles = (paths) => {
    addPaths(paths);
  };

  window.__rebindProgress = (pct, label) => {
    $("progress-fill").style.width = `${Math.round((pct || 0) * 100)}%`;
    $("status-text").textContent = label || "";
  };

  window.__rebindDone = (result) => {
    setBusy(false, "");
    state.lastResult = result;
    const outs = result.outputs || [];
    const firstPath = outs[0] || "";
    const firstName = firstPath.split(/[\\/]/).pop() || firstPath;

    $("result-title").textContent =
      outs.length === 1 ? firstName : `${outs.length} files saved`;

    const secs = ((result.duration_ms || 0) / 1000).toFixed(2);
    let delta = "";
    if (result.operation === "compress" && result.input_bytes > 0) {
      const pct = Math.round(((result.output_bytes - result.input_bytes) / result.input_bytes) * 100);
      delta = ` (${pct > 0 ? "+" : ""}${pct}%)`;
    }
    $("result-meta").textContent =
      `${formatBytes(result.input_bytes)} → ${formatBytes(result.output_bytes)}${delta} · ${secs}s`;

    const warnEl = $("result-warnings");
    if (result.warnings && result.warnings.length) {
      warnEl.textContent = result.warnings.join(" ");
      warnEl.classList.remove("hidden");
    } else {
      warnEl.classList.add("hidden");
    }

    $("result-panel").classList.remove("hidden");
  };

  window.__rebindError = (err) => {
    setBusy(false, "");
    showError(err.message, err.hint);
  };

  // Settings modal
  async function openSettings() {
    const s = await api().get_settings();
    state.settings = s;
    $("setting-engine").value = s.pdf_to_docx_engine;
    const wordOpt = $("setting-engine").querySelector('option[value="word"]');
    if (wordOpt) {
      wordOpt.disabled = !s.word_available;
    }
    $("word-availability-note").textContent = s.word_available
      ? "Microsoft Word detected on this machine."
      : "Microsoft Word not detected; use the fast pdf2docx engine.";
    $("setting-output-mode").value = s.output_mode;
    $("setting-custom-dir").value = s.custom_output_dir || "";
    $("custom-dir-row").classList.toggle("hidden", s.output_mode !== "custom");
    $("windows-menu-field").classList.toggle("hidden", !s.is_windows);
    $("setting-menu-toggle").checked = Boolean(s.menu_installed);
    $("menu-status-note").textContent = "";
    $("settings-backdrop").classList.remove("hidden");
  }

  function closeSettings() {
    $("settings-backdrop").classList.add("hidden");
    if (state.files.length) renderOperations();
  }

  async function persistSettings() {
    const mode = $("setting-output-mode").value;
    $("custom-dir-row").classList.toggle("hidden", mode !== "custom");
    state.settings = await api().save_settings({
      pdf_to_docx_engine: $("setting-engine").value,
      output_mode: mode,
      custom_output_dir: $("setting-custom-dir").value || null,
    });
  }

  function wireEvents() {
    const openPicker = async () => {
      if (state.busy) return;
      const chosen = await api().pick_files();
      if (chosen && chosen.length) await addPaths(chosen);
    };

    $("btn-choose").addEventListener("click", (e) => {
      e.stopPropagation();
      openPicker();
    });
    $("empty-state").addEventListener("click", openPicker);
    $("empty-state").addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        openPicker();
      }
    });
    $("btn-add-top").addEventListener("click", openPicker);
    $("btn-clear-top").addEventListener("click", resetQueue);
    $("btn-run").addEventListener("click", runCurrentJob);
    $("btn-dismiss-error").addEventListener("click", clearError);

    $("btn-open-output").addEventListener("click", () => {
      const path = state.lastResult && state.lastResult.outputs && state.lastResult.outputs[0];
      if (path) api().open_path(path);
    });
    $("btn-reveal-output").addEventListener("click", () => {
      const path = state.lastResult && state.lastResult.outputs && state.lastResult.outputs[0];
      if (path) api().reveal_in_explorer(path);
    });

    $("btn-settings").addEventListener("click", openSettings);
    $("btn-close-settings").addEventListener("click", closeSettings);
    $("settings-backdrop").addEventListener("click", (e) => {
      if (e.target === $("settings-backdrop")) closeSettings();
    });

    $("setting-engine").addEventListener("change", persistSettings);
    $("setting-output-mode").addEventListener("change", persistSettings);
    $("btn-pick-folder").addEventListener("click", async () => {
      const folder = await api().pick_folder();
      if (folder) {
        $("setting-custom-dir").value = folder;
        await persistSettings();
      }
    });
    $("setting-menu-toggle").addEventListener("change", async (e) => {
      const enabled = e.target.checked;
      const res = await api().toggle_context_menu(enabled);
      e.target.checked = Boolean(res.menu_installed);
      $("menu-status-note").textContent = res.ok
        ? enabled
          ? "Explorer context menu installed."
          : "Explorer context menu removed."
        : res.error || "Could not update registry.";
    });

    // Drag visual highlight (actual file paths arrive via pywebview native drop bridge)
    let dragDepth = 0;
    document.addEventListener("dragenter", (e) => {
      e.preventDefault();
      dragDepth += 1;
      document.body.classList.add("dragging-files");
      $("empty-state").classList.add("drag-over");
    });
    document.addEventListener("dragover", (e) => {
      e.preventDefault();
    });
    document.addEventListener("dragleave", () => {
      dragDepth = Math.max(0, dragDepth - 1);
      if (dragDepth === 0) {
        document.body.classList.remove("dragging-files");
        $("empty-state").classList.remove("drag-over");
      }
    });
    document.addEventListener("drop", (e) => {
      e.preventDefault();
      dragDepth = 0;
      document.body.classList.remove("dragging-files");
      $("empty-state").classList.remove("drag-over");
    });

    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape") {
        if (!$("settings-backdrop").classList.contains("hidden")) {
          closeSettings();
        } else {
          clearError();
        }
      } else if (
        e.key === "Enter" &&
        $("settings-backdrop").classList.contains("hidden") &&
        state.files.length > 0 &&
        document.activeElement &&
        document.activeElement.tagName !== "BUTTON"
      ) {
        runCurrentJob();
      }
    });
  }

  async function init() {
    wireEvents();
    state.settings = await api().get_settings();
    const initial = await api().get_initial_files();
    if (initial && initial.length) {
      await addPaths(initial);
    }
  }

  window.addEventListener("pywebviewready", init);
})();
