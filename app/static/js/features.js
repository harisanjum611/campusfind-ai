/* CampusFind AI — AI Campus Assistant, Chart.js dashboards, Upload dropzones */
(() => {
  "use strict";

  // ---------- Upload dropzone ----------
  document.addEventListener("DOMContentLoaded", () => {
    document.querySelectorAll("[data-dropzone]").forEach((dz) => {
      const input = dz.querySelector('input[type="file"]');
      const preview = dz.querySelector("[data-dz-preview]");
      const placeholder = dz.querySelector("[data-dz-placeholder]");
      const showFile = (file) => {
        if (!file || !file.type.startsWith("image/")) return;
        const reader = new FileReader();
        reader.onload = (e) => {
          preview.src = e.target.result;
          preview.classList.remove("hidden");
          placeholder?.classList.add("hidden");
        };
        reader.readAsDataURL(file);
      };
      input?.addEventListener("change", () => showFile(input.files[0]));
      dz.addEventListener("dragover", (e) => { e.preventDefault(); dz.classList.add("dragover"); });
      dz.addEventListener("dragleave", () => dz.classList.remove("dragover"));
      dz.addEventListener("drop", (e) => {
        e.preventDefault(); dz.classList.remove("dragover");
        if (e.dataTransfer.files.length && input) {
          input.files = e.dataTransfer.files;
          showFile(e.dataTransfer.files[0]);
        }
      });
    });

    // Character counters
    document.querySelectorAll("[data-char-target]").forEach((el) => {
      const target = document.getElementById(el.dataset.charTarget);
      if (!target) return;
      const update = () => { el.textContent = `${target.value.length}/${target.maxLength || "∞"}`; };
      target.addEventListener("input", update);
      update();
    });

    // Auto-init Assistant if present
    if (document.getElementById("chat-messages")) initAssistant();

    // Auto-init Admin analytics charts if present
    if (document.getElementById("chart-daily")) initAdminCharts();
  });

  // ---------- AI Campus Assistant ----------
  function formatMarkdownLite(text) {
    return CF.esc(text)
      .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
      .replace(/\*(.+?)\*/g, "<em>$1</em>")
      .replace(/\n\n+/g, "</p><p>")
      .replace(/\n/g, "<br>");
  }

  function initAssistant() {
    const msgsEl = document.getElementById("chat-messages");
    const form = document.getElementById("chat-form");
    const input = document.getElementById("chat-input");
    const convList = document.getElementById("conv-list");
    let convId = null;

    const appendMsg = (role, content, { items = [], actions = [], suggestions = [] } = {}) => {
      document.getElementById("chat-welcome")?.classList.add("hidden");
      const wrap = document.createElement("div");
      wrap.className = `msg ${role}`;
      const avatar = role === "user"
        ? `<div class="avatar avatar-sm">You</div>`
        : `<div class="avatar avatar-sm" style="background:linear-gradient(135deg,#059669,#39ff88)"><i data-lucide="bot" style="width:16px"></i></div>`;

      const cardsHtml = items.length ? `<div class="msg-cards">${items.map((i) => `
        <a href="${CF.esc(i.url)}" class="msg-card">
          ${i.image_url ? `<img src="${CF.esc(i.image_url)}" alt="">` : `<div class="ph"><i data-lucide="${CF.esc(i.icon)}"></i></div>`}
          <div class="min-w-0 flex-1">
            <div class="fw-600 text-sm truncate">${CF.esc(i.title)}</div>
            <div class="text-xs muted truncate">${CF.esc(i.location_name || i.category)} · ${CF.esc(i.event_date)}</div>
            ${i.relevance != null ? `<span class="text-xs" style="color:var(--accent)">${i.relevance}% match</span>` : ""}
          </div>
        </a>`).join("")}</div>` : "";

      const actionsHtml = actions.length ? `<div class="flex flex-wrap gap-2 mt-3">${actions.map((a) =>
        `<a href="${CF.esc(a.url)}" class="btn btn-sm btn-outline"><i data-lucide="${CF.esc(a.icon || "arrow-right")}"></i>${CF.esc(a.label)}</a>`
      ).join("")}</div>` : "";

      const suggHtml = suggestions.length ? `<div class="chips mt-3">${suggestions.map((s) =>
        `<button type="button" class="chip" data-suggest="${CF.esc(s)}">${CF.esc(s)}</button>`
      ).join("")}</div>` : "";

      wrap.innerHTML = `${avatar}<div class="msg-bubble"><p>${formatMarkdownLite(content)}</p>${cardsHtml}${actionsHtml}${suggHtml}</div>`;
      msgsEl.appendChild(wrap);
      CF.renderIcons(wrap);
      wrap.querySelectorAll("[data-suggest]").forEach((b) => b.addEventListener("click", () => send(b.dataset.suggest)));
      msgsEl.scrollTop = msgsEl.scrollHeight;
    };

    const showTyping = () => {
      const el = document.createElement("div");
      el.id = "typing-indicator";
      el.className = "msg assistant";
      el.innerHTML = `<div class="avatar avatar-sm"><i data-lucide="bot" style="width:16px"></i></div>
        <div class="msg-bubble"><div class="typing"><span></span><span></span><span></span></div></div>`;
      msgsEl.appendChild(el);
      CF.renderIcons(el);
      msgsEl.scrollTop = msgsEl.scrollHeight;
    };

    const send = async (text) => {
      text = (text || "").trim();
      if (!text) return;
      input.value = "";
      appendMsg("user", text);
      showTyping();
      try {
        const data = await CF.postJSON("/api/assistant/message", { message: text, conversation_id: convId });
        document.getElementById("typing-indicator")?.remove();
        if (!convId && data.conversation_id) {
          convId = data.conversation_id;
          const btn = document.createElement("button");
          btn.type = "button";
          btn.className = "chat-conv-btn active";
          btn.dataset.conv = convId;
          btn.innerHTML = `<span class="truncate">${CF.esc(text.slice(0, 40))}</span>`;
          btn.addEventListener("click", () => loadConv(convId, btn));
          convList?.querySelectorAll(".active").forEach((x) => x.classList.remove("active"));
          convList?.prepend(btn);
        }
        appendMsg("assistant", data.reply, data);
      } catch (err) {
        document.getElementById("typing-indicator")?.remove();
        CF.toast(err.message, "error");
      }
    };

    const loadConv = async (id, btn) => {
      convId = id;
      convList?.querySelectorAll(".active").forEach((x) => x.classList.remove("active"));
      btn?.classList.add("active");
      msgsEl.innerHTML = "";
      const data = await fetch(`/api/assistant/conversations/${id}`).then((r) => r.json());
      (data.messages || []).forEach((m) => appendMsg(m.role, m.content, { items: m.items || [] }));
    };

    form?.addEventListener("submit", (e) => { e.preventDefault(); send(input.value); });
    document.querySelectorAll("[data-suggest]").forEach((b) => b.addEventListener("click", () => send(b.dataset.suggest)));
    document.getElementById("new-chat")?.addEventListener("click", () => {
      convId = null;
      convList?.querySelectorAll(".active").forEach((x) => x.classList.remove("active"));
      msgsEl.querySelectorAll(".msg").forEach((m) => m.remove());
      document.getElementById("chat-welcome")?.classList.remove("hidden");
    });
    convList?.querySelectorAll("[data-conv]").forEach((b) => {
      b.addEventListener("click", (e) => {
        if (e.target.closest("[data-del-conv]")) return;
        loadConv(parseInt(b.dataset.conv, 10), b);
      });
    });
    convList?.querySelectorAll("[data-del-conv]").forEach((d) => {
      d.addEventListener("click", async (e) => {
        e.stopPropagation();
        const id = d.dataset.delConv;
        await CF.postJSON(`/api/assistant/conversations/${id}/delete`);
        d.closest("[data-conv]")?.remove();
        if (convId === parseInt(id, 10)) document.getElementById("new-chat")?.click();
      });
    });
  }

  // ---------- Admin Chart.js ----------
  function initAdminCharts() {
    if (!window.Chart) return;
    const charts = [];
    const palette = ["#10b981", "#39ff88", "#38bdf8", "#a78bfa", "#f59e0b", "#fb7185", "#2dd4bf", "#818cf8"];

    const themeColors = () => {
      const dark = document.documentElement.getAttribute("data-theme") !== "light";
      return { text: dark ? "#84ab9b" : "#557a6c", grid: dark ? "rgba(110,231,183,.1)" : "rgba(6,78,59,.08)" };
    };

    fetch("/admin/api/analytics").then((r) => r.json()).then((data) => {
      const tc = themeColors();
      const baseOpts = {
        responsive: true, maintainAspectRatio: false,
        plugins: { legend: { labels: { color: tc.text, boxWidth: 12, padding: 14 } } },
        scales: { x: { ticks: { color: tc.text }, grid: { color: tc.grid } }, y: { ticks: { color: tc.text, precision: 0 }, grid: { color: tc.grid }, beginAtZero: true } },
      };

      const mk = (id, cfg) => {
        const el = document.getElementById(id);
        if (el) charts.push(new Chart(el, cfg));
      };

      mk("chart-daily", {
        type: "line",
        data: { labels: data.daily.labels, datasets: [
          { label: "Lost", data: data.daily.lost, borderColor: "#f59e0b", backgroundColor: "rgba(245,158,11,.15)", fill: true, tension: .35 },
          { label: "Found", data: data.daily.found, borderColor: "#39ff88", backgroundColor: "rgba(57,255,136,.15)", fill: true, tension: .35 },
        ] },
        options: baseOpts,
      });

      mk("chart-categories", {
        type: "bar",
        data: { labels: data.lost_categories.labels, datasets: [{ label: "Lost reports", data: data.lost_categories.values, backgroundColor: "#10b981", borderRadius: 8 }] },
        options: { ...baseOpts, indexAxis: "y", plugins: { legend: { display: false } } },
      });

      mk("chart-locations", {
        type: "bar",
        data: { labels: data.locations.labels, datasets: [{ label: "Reports", data: data.locations.values, backgroundColor: "#38bdf8", borderRadius: 8 }] },
        options: { ...baseOpts, plugins: { legend: { display: false } } },
      });

      mk("chart-statuses", {
        type: "doughnut",
        data: { labels: data.statuses.labels, datasets: [{ data: data.statuses.values, backgroundColor: palette, borderWidth: 0 }] },
        options: { responsive: true, maintainAspectRatio: false, cutout: "66%", plugins: { legend: { position: "bottom", labels: { color: tc.text } } } },
      });

      mk("chart-scores", {
        type: "bar",
        data: { labels: data.score_distribution.labels, datasets: [{ label: "Matches", data: data.score_distribution.values, backgroundColor: "#a78bfa", borderRadius: 6 }] },
        options: { ...baseOpts, plugins: { legend: { display: false } } },
      });
    });

    window.addEventListener("cf:theme", () => {
      const tc = themeColors();
      charts.forEach((c) => {
        if (c.options.plugins?.legend?.labels) c.options.plugins.legend.labels.color = tc.text;
        ["x", "y"].forEach((ax) => {
          if (c.options.scales?.[ax]) { c.options.scales[ax].ticks.color = tc.text; c.options.scales[ax].grid.color = tc.grid; }
        });
        c.update();
      });
    });
  }
})();
