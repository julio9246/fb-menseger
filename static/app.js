(() => {
  const pagesList = document.getElementById("pages-list");
  const emptyState = document.getElementById("empty-state");

  const defaultMessageInput = document.getElementById("default-message-input");
  const saveDefaultBtn = document.getElementById("save-default-btn");

  const modalOverlay = document.getElementById("page-modal-overlay");
  const modalTitle = document.getElementById("modal-title");
  const pageForm = document.getElementById("page-form");
  const editPageIdInput = document.getElementById("edit-page-id");
  const apelidoInput = document.getElementById("apelido-input");
  const pageIdInput = document.getElementById("page-id-input");
  const tokenInput = document.getElementById("token-input");
  const tokenHelper = document.getElementById("token-helper");
  const tokenToggle = document.getElementById("token-toggle");
  const messageInput = document.getElementById("message-input");
  const messagePreview = document.getElementById("message-preview");

  const newPageBtn = document.getElementById("new-page-btn");
  const cancelModalBtn = document.getElementById("cancel-modal-btn");

  let defaultMessageCache = "";

  // ---------------- Toast ----------------
  function toast(message, type = "success") {
    const el = document.createElement("div");
    el.className = `toast ${type}`;
    el.textContent = message;
    document.getElementById("toast-container").appendChild(el);
    setTimeout(() => el.remove(), 3500);
  }

  async function api(path, options = {}) {
    const resp = await fetch(path, {
      headers: { "Content-Type": "application/json" },
      ...options,
    });
    if (resp.status === 401) {
      window.location.href = "/login";
      throw new Error("not authenticated");
    }
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || "Erro inesperado.");
    }
    return data;
  }

  // ---------------- Mensagem padrão ----------------
  async function loadSettings() {
    const data = await api("/api/settings");
    defaultMessageCache = data.default_message || "";
    defaultMessageInput.value = defaultMessageCache;
  }

  saveDefaultBtn.addEventListener("click", async () => {
    const text = defaultMessageInput.value.trim();
    if (!text) {
      toast("A mensagem padrão não pode ficar vazia.", "error");
      return;
    }
    try {
      await api("/api/settings", {
        method: "PUT",
        body: JSON.stringify({ default_message: text }),
      });
      defaultMessageCache = text;
      renderPages(currentPages);
      toast("Mensagem padrão salva.");
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // ---------------- Lista de páginas ----------------
  let currentPages = [];

  function initials(name) {
    return (name || "?").trim().charAt(0).toUpperCase();
  }

  function escapeHtml(str) {
    const div = document.createElement("div");
    div.textContent = str || "";
    return div.innerHTML;
  }

  function renderPages(pages) {
    currentPages = pages;
    pagesList.innerHTML = "";

    if (!pages.length) {
      emptyState.style.display = "block";
      return;
    }
    emptyState.style.display = "none";

    for (const page of pages) {
      const card = document.createElement("div");
      card.className = "page-card";

      const isCustom = !!page.message;
      const badgeClass = isCustom ? "custom" : "default";
      const badgeText = isCustom
        ? page.message
        : `Usa a mensagem padrão${defaultMessageCache ? ": “" + defaultMessageCache + "”" : ""}`;

      card.innerHTML = `
        <div class="page-avatar">${escapeHtml(initials(page.apelido))}</div>
        <div class="page-info">
          <div class="apelido">${escapeHtml(page.apelido)}</div>
          <div class="page-id">Page ID: ${escapeHtml(page.page_id)}</div>
          <div class="msg-badge ${badgeClass}" title="${escapeHtml(badgeText)}">${escapeHtml(badgeText)}</div>
        </div>
        <div class="page-actions">
          <button class="btn btn-icon" title="Editar" data-action="edit" data-id="${escapeHtml(page.page_id)}">✏️</button>
          <button class="btn btn-icon danger" title="Remover" data-action="delete" data-id="${escapeHtml(page.page_id)}">🗑️</button>
        </div>
      `;
      pagesList.appendChild(card);
    }
  }

  pagesList.addEventListener("click", (e) => {
    const btn = e.target.closest("button[data-action]");
    if (!btn) return;
    const pageId = btn.dataset.id;
    const page = currentPages.find((p) => p.page_id === pageId);
    if (btn.dataset.action === "edit") {
      openModal(page);
    } else if (btn.dataset.action === "delete") {
      deletePage(page);
    }
  });

  async function loadPages() {
    const pages = await api("/api/pages");
    renderPages(pages);
  }

  async function deletePage(page) {
    if (!confirm(`Remover a página "${page.apelido}"? Ela vai parar de receber respostas automáticas.`)) {
      return;
    }
    try {
      await api(`/api/pages/${encodeURIComponent(page.page_id)}`, { method: "DELETE" });
      toast("Página removida.");
      loadPages();
    } catch (err) {
      toast(err.message, "error");
    }
  }

  // ---------------- Modal ----------------
  function openModal(page) {
    pageForm.reset();
    if (page) {
      modalTitle.textContent = "Editar página";
      editPageIdInput.value = page.page_id;
      apelidoInput.value = page.apelido;
      pageIdInput.value = page.page_id;
      pageIdInput.disabled = true;
      tokenInput.placeholder = page.token_preview || "Cole um novo token";
      tokenHelper.style.display = "block";
      messageInput.value = page.message || "";
    } else {
      modalTitle.textContent = "Nova página";
      editPageIdInput.value = "";
      pageIdInput.disabled = false;
      tokenInput.placeholder = "Cole o token da página";
      tokenHelper.style.display = "none";
    }
    tokenInput.value = "";
    tokenInput.type = "password";
    tokenToggle.textContent = "mostrar";
    updatePreview();
    modalOverlay.classList.remove("hidden");
    apelidoInput.focus();
  }

  function closeModal() {
    modalOverlay.classList.add("hidden");
  }

  newPageBtn.addEventListener("click", () => openModal(null));
  cancelModalBtn.addEventListener("click", closeModal);
  modalOverlay.addEventListener("click", (e) => {
    if (e.target === modalOverlay) closeModal();
  });

  tokenToggle.addEventListener("click", () => {
    const showing = tokenInput.type === "text";
    tokenInput.type = showing ? "password" : "text";
    tokenToggle.textContent = showing ? "mostrar" : "esconder";
  });

  function updatePreview() {
    const text = messageInput.value.trim() || defaultMessageCache || "Sua mensagem aparece aqui...";
    messagePreview.textContent = text;
  }
  messageInput.addEventListener("input", updatePreview);

  pageForm.addEventListener("submit", async (e) => {
    e.preventDefault();
    const editingId = editPageIdInput.value;
    const payload = {
      apelido: apelidoInput.value.trim(),
      access_token: tokenInput.value.trim(),
      message: messageInput.value.trim(),
    };

    try {
      if (editingId) {
        await api(`/api/pages/${encodeURIComponent(editingId)}`, {
          method: "PUT",
          body: JSON.stringify(payload),
        });
        toast("Página atualizada.");
      } else {
        payload.page_id = pageIdInput.value.trim();
        if (!payload.page_id) {
          toast("Informe o Page ID.", "error");
          return;
        }
        if (!payload.access_token) {
          toast("Informe o Page Access Token.", "error");
          return;
        }
        await api("/api/pages", {
          method: "POST",
          body: JSON.stringify(payload),
        });
        toast("Página adicionada.");
      }
      closeModal();
      loadPages();
    } catch (err) {
      toast(err.message, "error");
    }
  });

  // ---------------- Init ----------------
  (async function init() {
    try {
      await loadSettings();
      await loadPages();
    } catch (err) {
      console.error(err);
    }
  })();
})();
