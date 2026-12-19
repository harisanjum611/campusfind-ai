/* CampusFind AI — Core client helpers: icons, theme, sidebar, CSRF fetch, toasts, notification polling */
(() => {
  "use strict";

  const csrfToken = () => document.querySelector('meta[name="csrf-token"]')?.content || "";
  window.CF = { csrfToken };

  // ---------- Icons ----------
  const renderIcons = (root = document) => {
    if (window.lucide) window.lucide.createIcons({ root });
  };
  window.CF.renderIcons = renderIcons;

  // ---------- Theme (dark / light) ----------
  const applyTheme = (theme) => {
    document.documentElement.setAttribute("data-theme", theme);
    localStorage.setItem("cf-theme", theme);
    document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
      const icon = btn.querySelector("i, svg");
      if (icon) icon.setAttribute("data-lucide", theme === "dark" ? "sun" : "moon");
    });
    renderIcons();
    window.dispatchEvent(new CustomEvent("cf:theme", { detail: theme }));
  };

  // ---------- Toast helper ----------
  const toastContainer = () => {
    let el = document.getElementById("toasts");
    if (!el) {
      el = document.createElement("div");
      el.id = "toasts";
      el.className = "toasts";
      document.body.appendChild(el);
    }
    return el;
  };

  const ICONS = { success: "check-circle-2", error: "alert-circle", warning: "alert-triangle", info: "info", reward: "award" };

  window.CF.toast = (message, kind = "info", title = null) => {
    const t = document.createElement("div");
    t.className = `toast ${kind}`;
    t.innerHTML = `<i data-lucide="${ICONS[kind] || "info"}"></i>
      <div class="flex-1">${title ? `<div class="fw-700">${esc(title)}</div>` : ""}<div>${esc(message)}</div></div>
      <button class="toast-close" aria-label="Dismiss"><i data-lucide="x"></i></button>`;
    toastContainer().appendChild(t);
    renderIcons(t);
    const remove = () => { t.classList.add("hide"); setTimeout(() => t.remove(), 300); };
    t.querySelector(".toast-close").addEventListener("click", remove);
    setTimeout(remove, 6000);
  };

  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  window.CF.esc = esc;

  window.CF.postJSON = async (url, body = {}) => {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-CSRFToken": csrfToken(), Accept: "application/json" },
      body: JSON.stringify(body),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) throw new Error(data.error || data.message || `Request failed (${resp.status})`);
    return data;
  };

  // ---------- Notification polling ----------
  const initNotifications = () => {
    const bell = document.getElementById("notif-dropdown");
    if (!bell) return;
    const pollSec = parseInt(bell.dataset.poll || "15", 10);
    const listEl = document.getElementById("notif-list");
    const countEl = document.getElementById("notif-count");
    let latestId = 0;
    let firstLoad = true;

    const notifIcon = (t) => ({ match: "sparkles", claim_approved: "check-circle-2", claim_rejected: "x-circle",
      item_returned: "package-check", reward: "award", admin: "megaphone", claim_submitted: "shield-alert" }[t] || "bell");

    const renderList = (items) => {
      if (!items.length) {
        listEl.innerHTML = `<div class="empty" style="padding:1.5rem"><p class="muted text-sm mb-0">You're all caught up.</p></div>`;
        return;
      }
      listEl.innerHTML = items.map((n) => `
        <a href="${esc(n.link || "/notifications")}" class="notif ${n.is_read ? "" : "unread"}" data-nid="${n.id}">
          <div class="notif-icon"><i data-lucide="${notifIcon(n.type)}"></i></div>
          <div class="flex-1 min-w-0">
            <div class="notif-title">${esc(n.title)}</div>
            <div class="notif-msg">${esc(n.message)}</div>
          </div>
          ${n.is_read ? "" : '<span class="notif-dot"></span>'}
        </a>`).join("");
      renderIcons(listEl);
      listEl.querySelectorAll("[data-nid]").forEach((a) => {
        a.addEventListener("click", () => {
          fetch(`/api/notifications/${a.dataset.nid}/read`, { method: "POST", headers: { "X-CSRFToken": csrfToken() }, keepalive: true });
        });
      });
    };

    const updateBadge = (unread) => {
      countEl.textContent = unread > 99 ? "99+" : unread;
      countEl.classList.toggle("hidden", unread <= 0);
    };

    const poll = async () => {
      try {
        const resp = await fetch(`/api/notifications?after=${latestId}`, { headers: { Accept: "application/json" } });
        if (!resp.ok) return;
        const data = await resp.json();
        updateBadge(data.unread);
        renderList(data.recent || []);
        if (!firstLoad && data.new?.length) {
          countEl.classList.remove("pulse");
          void countEl.offsetWidth;
          countEl.classList.add("pulse");
          data.new.slice(0, 2).forEach((n) => window.CF.toast(n.message, n.type === "reward" ? "reward" : "info", n.title));
        }
        latestId = data.latest_id || latestId;
        firstLoad = false;
      } catch { /* ignore transient network errors */ }
    };

    document.getElementById("notif-read-all")?.addEventListener("click", async (e) => {
      e.stopPropagation();
      await window.CF.postJSON("/api/notifications/read-all");
      updateBadge(0);
      listEl.querySelectorAll(".notif.unread").forEach((el) => el.classList.remove("unread"));
      listEl.querySelectorAll(".notif-dot").forEach((el) => el.remove());
    });

    poll();
    setInterval(() => { if (!document.hidden) poll(); }, pollSec * 1000);
  };

  // ---------- Boot ----------
  document.addEventListener("DOMContentLoaded", () => {
    renderIcons();
    applyTheme(localStorage.getItem("cf-theme") || document.documentElement.getAttribute("data-theme") || "dark");

    document.querySelectorAll("[data-theme-toggle]").forEach((btn) =>
      btn.addEventListener("click", () => applyTheme(document.documentElement.getAttribute("data-theme") === "dark" ? "light" : "dark"))
    );

    // Mobile sidebar
    document.querySelectorAll("[data-sidebar-toggle]").forEach((b) =>
      b.addEventListener("click", () => document.body.classList.toggle("sidebar-open"))
    );
    document.querySelector(".sidebar-overlay")?.addEventListener("click", () => document.body.classList.remove("sidebar-open"));

    // Dropdowns
    document.querySelectorAll("[data-dropdown]").forEach((dd) => {
      dd.querySelector("[data-dropdown-btn]")?.addEventListener("click", (e) => {
        e.stopPropagation();
        const wasOpen = dd.classList.contains("open");
        document.querySelectorAll("[data-dropdown].open").forEach((o) => o.classList.remove("open"));
        if (!wasOpen) dd.classList.add("open");
      });
    });
    document.addEventListener("click", (e) => {
      if (!e.target.closest("[data-dropdown]")) document.querySelectorAll("[data-dropdown].open").forEach((o) => o.classList.remove("open"));
    });

    // Tabs
    document.querySelectorAll("[data-tabs]").forEach((group) => {
      const btns = group.querySelectorAll("[data-tab]");
      const root = group.parentElement;
      btns.forEach((b) => b.addEventListener("click", () => {
        btns.forEach((x) => x.classList.toggle("active", x === b));
        root.querySelectorAll("[data-tab-panel]").forEach((p) => p.classList.toggle("active", p.dataset.tabPanel === b.dataset.tab));
      }));
    });

    // Scroll reveal + animated bars
    const io = new IntersectionObserver((entries) => {
      entries.forEach((en) => { if (en.isIntersecting) { en.target.classList.add("visible"); io.unobserve(en.target); } });
    }, { threshold: 0.08 });
    document.querySelectorAll(".reveal").forEach((el) => io.observe(el));

    requestAnimationFrame(() => {
      document.querySelectorAll("[data-width]").forEach((el) => { el.style.width = el.dataset.width; });
    });

    // Confirm modal for destructive forms
    const modal = document.getElementById("confirm-modal");
    if (modal) {
      let pendingForm = null;
      document.querySelectorAll("form[data-confirm]").forEach((f) => {
        f.addEventListener("submit", (e) => {
          if (f.dataset.confirmed === "1") return;
          e.preventDefault();
          pendingForm = f;
          modal.querySelector("[data-confirm-title]").textContent = f.dataset.confirmTitle || "Are you sure?";
          modal.querySelector("[data-confirm-msg]").textContent = f.dataset.confirm;
          modal.classList.add("open");
        });
      });
      modal.querySelector("[data-confirm-cancel]")?.addEventListener("click", () => modal.classList.remove("open"));
      modal.querySelector("[data-confirm-ok]")?.addEventListener("click", () => {
        modal.classList.remove("open");
        if (pendingForm) { pendingForm.dataset.confirmed = "1"; pendingForm.submit(); }
      });
    }

    // Dismiss existing flashed toasts
    document.querySelectorAll("#toasts .toast").forEach((t) => {
      t.querySelector(".toast-close")?.addEventListener("click", () => t.remove());
      setTimeout(() => { t.classList.add("hide"); setTimeout(() => t.remove(), 300); }, 6500);
    });

    initNotifications();
  });
})();
