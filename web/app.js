(() => {
  const PENDING_PACK_KEY = "relief_planner_pending_pack_v1";

  const introSteps = Array.from(document.querySelectorAll(".intro-step"));
  const revealEls = Array.from(document.querySelectorAll(".reveal"));
  const vortexStage = document.getElementById("vortexStage");
  const introHud = document.getElementById("introHud");
  const introProgressFill = document.getElementById("introProgressFill");
  const skipIntroBtn = document.getElementById("skipIntroBtn");
  const replayIntroBtn = document.getElementById("replayIntroBtn");
  const ctaFinale = document.getElementById("cta-finale");

  const heroPackUpload = document.getElementById("heroPackUpload");
  const finalePackUpload = document.getElementById("finalePackUpload");
  const openPasteModalBtn = document.getElementById("openPasteModalBtn");
  const pasteModal = document.getElementById("pasteModal");
  const closePasteModalBtn = document.getElementById("closePasteModalBtn");
  const cancelPasteBtn = document.getElementById("cancelPasteBtn");
  const submitPasteBtn = document.getElementById("submitPasteBtn");
  const pastePackInput = document.getElementById("pastePackInput");

  let autoScrollRaf = null;
  let scrollTimer = null;
  let isAutoScrolling = false;

  const observer = new IntersectionObserver(
    (entries) => {
      entries.forEach((entry) => {
        if (!entry.isIntersecting) return;
        entry.target.classList.add("is-visible");
        observer.unobserve(entry.target);
      });
    },
    { threshold: 0.14 }
  );

  revealEls.forEach((el) => observer.observe(el));

  function stopAutoScroll(markDone = true) {
    isAutoScrolling = false;
    if (autoScrollRaf) cancelAnimationFrame(autoScrollRaf);
    if (scrollTimer) clearTimeout(scrollTimer);
    if (markDone) {
      if (introProgressFill) introProgressFill.style.width = "100%";
      introHud?.classList.add("is-done");
    }
  }

  function startFullPageScroll(durationMs = 5200) {
    const maxScroll = document.documentElement.scrollHeight - window.innerHeight;
    if (maxScroll <= 0) {
      stopAutoScroll(true);
      return;
    }

    isAutoScrolling = true;
    const startY = window.scrollY;
    const distance = maxScroll - startY;
    const startTime = performance.now();

    function step(now) {
      if (!isAutoScrolling) return;
      const elapsed = now - startTime;
      const t = Math.min(elapsed / durationMs, 1);
      const eased = -(Math.cos(Math.PI * t) - 1) / 2;
      window.scrollTo({ top: startY + distance * eased, behavior: "instant" });
      if (introProgressFill) {
        introProgressFill.style.width = `${Math.round(28 + t * 72)}%`;
      }
      if (t < 1) {
        autoScrollRaf = requestAnimationFrame(step);
      } else {
        stopAutoScroll(true);
      }
    }
    autoScrollRaf = requestAnimationFrame(step);
  }

  function playFullIntro() {
    stopAutoScroll(false);
    window.scrollTo({ top: 0, behavior: "instant" });
    introHud?.classList.remove("is-done");
    if (introProgressFill) introProgressFill.style.width = "10%";

    introSteps.forEach((el) => el.classList.remove("is-visible"));
    revealEls.forEach((el) => {
      el.classList.remove("is-visible");
      observer.observe(el);
    });
    vortexStage?.classList.remove("is-animating");
    void document.body.offsetHeight;

    const delays = { 1: 40, 2: 140, 3: 240 };
    introSteps.forEach((el) => {
      const step = Number(el.dataset.step || 1);
      setTimeout(() => el.classList.add("is-visible"), delays[step] ?? 80);
    });

    setTimeout(() => {
      vortexStage?.classList.add("is-animating");
      if (introProgressFill) introProgressFill.style.width = "28%";
    }, 245);

    scrollTimer = setTimeout(() => {
      startFullPageScroll(5200);
    }, 1850);
  }

  function handlePackText(rawText, filename = "pasted_pack.txt", dataB64 = null) {
    const trimmed = (rawText || "").trim();
    if (!trimmed && !dataB64) return;
    try {
      sessionStorage.setItem(
        PENDING_PACK_KEY,
        JSON.stringify({ name: filename, text: trimmed, data_b64: dataB64, ts: Date.now() })
      );
    } catch {
      // ignore quota
    }
    window.location.href = "home.html?mode=upload";
  }

  function fileToBase64(file) {
    return new Promise((resolve) => {
      if (!file || file.size > 2500000) return resolve(null);
      const r = new FileReader();
      r.onload = () => {
        const s = String(r.result || "");
        const idx = s.indexOf(",");
        resolve(idx >= 0 ? s.slice(idx + 1) : null);
      };
      r.onerror = () => resolve(null);
      r.readAsDataURL(file);
    });
  }

  function bindFileUpload(inputEl) {
    inputEl?.addEventListener("change", async (e) => {
      const files = e.target.files;
      if (!files || !files.length) return;
      try {
        const b64 = files.length === 1 ? await fileToBase64(files[0]) : null;
        let extractedText = "";
        let label = files[0].name;
        try {
          const res = await window.ReliefFileParser.extractFiles(files);
          extractedText = res.text || "";
          if (res.names?.length) {
            label = res.names.length > 1 ? `${res.names.length} files (${res.names.join(", ")})` : res.names[0];
          }
        } catch (innerErr) {
          if (!b64) throw innerErr;
        }
        handlePackText(extractedText, label, b64);
      } catch (err) {
        alert(err?.message || "Could not read the selected file(s).");
      } finally {
        e.target.value = "";
      }
    });
  }

  bindFileUpload(heroPackUpload);
  bindFileUpload(finalePackUpload);

  function closeModal() {
    if (pasteModal) pasteModal.hidden = true;
  }

  openPasteModalBtn?.addEventListener("click", () => {
    stopAutoScroll(true);
    if (pasteModal) pasteModal.hidden = false;
    pastePackInput?.focus();
  });
  closePasteModalBtn?.addEventListener("click", closeModal);
  cancelPasteBtn?.addEventListener("click", closeModal);
  pasteModal?.addEventListener("click", (e) => {
    if (e.target === pasteModal) closeModal();
  });
  submitPasteBtn?.addEventListener("click", () => {
    handlePackText(pastePackInput?.value || "", "pasted_pack.txt");
  });

  window.addEventListener("wheel", () => isAutoScrolling && stopAutoScroll(true), { passive: true });
  window.addEventListener("touchstart", () => isAutoScrolling && stopAutoScroll(true), { passive: true });

  skipIntroBtn?.addEventListener("click", () => {
    stopAutoScroll(true);
    revealEls.forEach((el) => el.classList.add("is-visible"));
    ctaFinale?.scrollIntoView({ behavior: "smooth" });
  });

  async function loadModelHealth() {
    const tag = document.getElementById("modelStatusTag");
    if (!tag) return;
    let h = window.__RELIEF_DATA__?.health || null;
    if (!h && window.location.protocol.startsWith("http")) {
      try {
        const r = await fetch("/api/health");
        if (r.ok) h = await r.json();
      } catch {
        // offline standalone
      }
    }
    if (h && Array.isArray(h.chain)) {
      const ready = h.chain.find((m) => m.reachable) || h.chain[0];
      if (ready) {
        const loc = ready.locality === "local" ? "Local" : "Cloud";
        const st = ready.reachable ? "Ready" : "Standby";
        tag.textContent = `${loc}: ${ready.model} (${st})`;
      }
    }
  }

  replayIntroBtn?.addEventListener("click", playFullIntro);
  window.addEventListener("DOMContentLoaded", () => {
    playFullIntro();
    loadModelHealth();
  });
})();
