const AppUtils = (() => {
  let currentUser = null;

  function setCurrentUser(user) {
    currentUser = user || null;
    if (currentUser) {
      sessionStorage.setItem("current_user", JSON.stringify(currentUser));
    } else {
      sessionStorage.removeItem("current_user");
    }
  }

  function getCurrentUser() {
    if (currentUser) return currentUser;
    const raw = sessionStorage.getItem("current_user");
    if (!raw) return null;
    try {
      currentUser = JSON.parse(raw);
      return currentUser;
    } catch (_) {
      return null;
    }
  }

  function clearAuth() {
    setCurrentUser(null);
  }

  function $(id) {
    return document.getElementById(id);
  }

  function formatTimestamp(iso) {
    if (!iso) return "";
    const d = new Date(iso);
    return d.toLocaleString();
  }

  async function apiFetch(url, options = {}) {
    const opts = { ...options };
    opts.credentials = "same-origin";
    const res = await fetch(url, opts);
    let data = null;
    try {
      data = await res.json();
    } catch (e) {
      data = null;
    }
    if (!res.ok) {
      const msg = data?.detail || data?.message || `HTTP ${res.status}`;
      throw new Error(msg);
    }
    return data;
  }

  async function fetchMe() {
    const me = await apiFetch("/api/auth/me");
    setCurrentUser(me);
    return me;
  }

  function redirectToLogin() {
    const next = encodeURIComponent(window.location.pathname);
    window.location.href = `/login?next=${next}`;
  }

  async function requireAuth(allowedRoles) {
    try {
      const me = await fetchMe();
      if (allowedRoles && !allowedRoles.includes(me.role)) {
        redirectToLogin();
        return null;
      }
      return me;
    } catch (_) {
      clearAuth();
      redirectToLogin();
      return null;
    }
  }

  function clearNode(el) {
    while (el.firstChild) el.removeChild(el.firstChild);
  }

  function renderAttachments(container, attachments) {
    if (!attachments || attachments.length === 0) return;

    attachments.forEach((att) => {
      const wrap = document.createElement("div");
      wrap.className = "attachment";

      const meta = document.createElement("div");
      meta.textContent = `${att.name} (${att.content_type}, ${Math.round((att.size_bytes || 0) / 1024)} KB)`;
      wrap.appendChild(meta);

      if (att.content_type.startsWith("image/")) {
        const img = document.createElement("img");
        img.src = att.url;
        img.alt = att.name;
        wrap.appendChild(img);
      } else if (att.content_type === "video/mp4") {
        const video = document.createElement("video");
        video.controls = true;
        video.src = att.url;
        wrap.appendChild(video);
      }

      const dl = document.createElement("a");
      dl.href = att.url;
      dl.textContent = "Download";
      dl.setAttribute("download", att.name);
      wrap.appendChild(dl);

      container.appendChild(wrap);
    });
  }

  function renderMessage(container, message) {
    clearNode(container);
    if (!message) {
      const empty = document.createElement("div");
      empty.className = "message";
      empty.textContent = "No messages yet.";
      container.appendChild(empty);
      return;
    }

    const msg = document.createElement("div");
    msg.className = "message";

    const meta = document.createElement("div");
    meta.className = "message-meta";
    meta.textContent = `${message.sender_role} • ${formatTimestamp(message.created_at)}`;

    const body = document.createElement("div");
    body.textContent = message.text || "(no text)";

    msg.appendChild(meta);
    msg.appendChild(body);
    renderAttachments(msg, message.attachments || []);

    container.appendChild(msg);
  }

  function stateText(flag) {
    if (flag === 1) return "Last message from Terminal";
    if (flag === 0) return "Last message from Controller";
    return "No messages yet";
  }

  return {
    $,
    apiFetch,
    renderMessage,
    clearNode,
    formatTimestamp,
    stateText,
    setCurrentUser,
    getCurrentUser,
    clearAuth,
    requireAuth,
    renderAttachments,
  };
})();
