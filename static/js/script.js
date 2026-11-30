/**
 * BRAIN AI — ENTERPRISE CLIENT ENGINE
 * Handles Theme, ChatGPT-style chat, RAG citations, History, Admin, and Uploads.
 */

document.addEventListener("DOMContentLoaded", () => {
  initTheme();
  initLucideIcons();
  initTextarea();
  initKeyboardShortcuts();
  initQuickDropZone();
  initFullDropZone();
  updateSendButtonState();
});

// ==================== ICONS & THEME ====================
function initLucideIcons() {
  if (window.lucide) {
    window.lucide.createIcons();
  }
}

function initTheme() {
  const savedTheme = localStorage.getItem("brain_ai_theme") || "dark";
  setTheme(savedTheme, false);
}

function setTheme(theme, save = true) {
  document.documentElement.setAttribute("data-theme", theme);
  if (save) {
    localStorage.setItem("brain_ai_theme", theme);
  }

  // Update Modal Buttons
  const darkBtn = document.getElementById("themeDarkBtn");
  const lightBtn = document.getElementById("themeLightBtn");
  if (darkBtn && lightBtn) {
    darkBtn.classList.toggle("active", theme === "dark");
    lightBtn.classList.toggle("active", theme === "light");
  }

  // Update Header Icon
  const headerIcon = document.getElementById("headerThemeIcon");
  if (headerIcon) {
    headerIcon.setAttribute("data-lucide", theme === "dark" ? "sun" : "moon");
  }

  // Update Highlight.js Theme
  const hlTheme = document.getElementById("highlightTheme");
  if (hlTheme) {
    hlTheme.href = theme === "dark"
      ? "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github-dark.min.css"
      : "https://cdnjs.cloudflare.com/ajax/libs/highlight.js/11.9.0/styles/github.min.css";
  }

  initLucideIcons();
}

function toggleTheme() {
  const current = document.documentElement.getAttribute("data-theme") || "dark";
  setTheme(current === "dark" ? "light" : "dark");
}

// ==================== SIDEBAR MANAGEMENT ====================
function toggleSidebar(forceState) {
  const wrapper = document.getElementById("chatApp");
  if (!wrapper) return;

  const isMobile = window.innerWidth <= 768;

  if (isMobile) {
    wrapper.classList.remove("sidebar-collapsed");
    if (typeof forceState === "boolean") {
      wrapper.classList.toggle("sidebar-open", forceState);
    } else {
      wrapper.classList.toggle("sidebar-open");
    }
  } else {
    wrapper.classList.remove("sidebar-open");
    if (typeof forceState === "boolean") {
      wrapper.classList.toggle("sidebar-collapsed", !forceState);
    } else {
      wrapper.classList.toggle("sidebar-collapsed");
    }
  }
  initLucideIcons();
}

// ==================== KEYBOARD SHORTCUTS ====================
function initKeyboardShortcuts() {
  document.addEventListener("keydown", (e) => {
    // Cmd+K or Ctrl+K -> New Chat
    if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
      e.preventDefault();
      startNewChat();
    }
    // Escape -> Close Modals
    if (e.key === "Escape") {
      closeSettingsModal();
      toggleSidebar(false);
    }
  });
}

// ==================== TEXTAREA AUTO-RESIZE ====================
function initTextarea() {
  const textarea = document.getElementById("chatTextarea");
  if (textarea) {
    autoResizeTextarea(textarea);
  }
}

function autoResizeTextarea(el) {
  if (!el) return;
  el.style.height = "auto";
  const newHeight = Math.min(el.scrollHeight, 160);
  el.style.height = Math.max(newHeight, 24) + "px";
}

function handleTextareaKeydown(e) {
  if (e.key === "Enter" && !e.shiftKey) {
    e.preventDefault();
    const form = document.getElementById("chatForm");
    if (form) {
      form.requestSubmit();
    }
  }
}

// ==================== CHAT STREAM & SUBMISSION ====================
let lastSubmittedQuestion = "";
let isGenerating = false;

async function handleChatSubmit(e) {
  if (e) e.preventDefault();
  if (isGenerating) return;

  const textarea = document.getElementById("chatTextarea");
  const sendBtn = document.getElementById("sendBtn");
  const question = textarea ? textarea.value.trim() : "";

  if (!question) return;

  lastSubmittedQuestion = question;
  textarea.value = "";
  autoResizeTextarea(textarea);
  updateSendButtonState();

  // 1. Hide welcome screen
  const welcome = document.getElementById("welcomeScreen");
  if (welcome) welcome.classList.add("hidden");

  // 2. Render user message bubble
  appendUserMessage(question);

  // 3. Show thinking state
  setGeneratingState(true);
  scrollToBottom();

  const startTime = performance.now();
  console.log("[BRAIN AI] Sending message to Ollama:", question);
  appendTerminalLog(`> [USER] ${question}`, "user");
  appendTerminalLog(`> [LLM] Streaming response with Ollama (qwen2.5:3b)...`, "cyan");

  try {
    const response = await fetch("/api/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question, stream: true })
    });

    if (!response.ok) {
      const errData = await response.json().catch(() => ({}));
      throw new Error(errData.error || `Server error (${response.status})`);
    }

    const contentType = response.headers.get("content-type") || "";

    if (contentType.includes("text/event-stream") && response.body) {
      setGeneratingState(false); // Hide thinking spinner once stream arrives

      const stream = document.getElementById("messagesStream");
      const aiRow = document.createElement("div");
      aiRow.className = "msg-row msg-ai";
      aiRow.innerHTML = `
        <div class="gemini-sparkle-badge pulse-glow" title="Gemini AI (Ollama)">
          <i data-lucide="sparkles"></i>
        </div>
        <div class="msg-content-wrap">
          <div class="msg-markdown"><span class="typing-cursor">▌</span></div>
          <div class="sources-slot"></div>
          <div class="msg-actions-toolbar hidden">
            <button type="button" class="btn-action-tool" onclick="copyResponseText(this)" title="Copy response">
              <i data-lucide="copy"></i>
              <span>Copy</span>
            </button>
            <button type="button" class="btn-action-tool" onclick="handleFeedback(this, 'up')" title="Good response">
              <i data-lucide="thumbs-up"></i>
            </button>
            <button type="button" class="btn-action-tool" onclick="handleFeedback(this, 'down')" title="Poor response">
              <i data-lucide="thumbs-down"></i>
            </button>
            <button type="button" class="btn-action-tool" onclick="regenerateLastResponse()" title="Regenerate answer">
              <i data-lucide="rotate-cw"></i>
              <span>Regenerate</span>
            </button>
          </div>
        </div>
      `;
      stream.appendChild(aiRow);
      initLucideIcons();

      const markdownEl = aiRow.querySelector(".msg-markdown");
      const toolbarEl = aiRow.querySelector(".msg-actions-toolbar");

      let accumulatedText = "";
      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n\n");
        buffer = lines.pop();

        for (const line of lines) {
          const trimmed = line.trim();
          if (trimmed.startsWith("data: ")) {
            try {
              const payload = JSON.parse(trimmed.slice(6));
              if (!payload.done && payload.token) {
                accumulatedText += payload.token;

                // Live Markdown render with blinking typing cursor
                let liveParsed = "";
                if (window.marked && window.DOMPurify) {
                  liveParsed = DOMPurify.sanitize(marked.parse(accumulatedText));
                } else {
                  liveParsed = escapeHtml(accumulatedText).replace(/\n/g, "<br>");
                }
                markdownEl.innerHTML = liveParsed + `<span class="typing-cursor">▌</span>`;
                scrollToBottom();
              }
            } catch (parseErr) {
              console.warn("Stream line parse warning:", parseErr);
            }
          }
        }
      }

      // Finalize Markdown without cursor
      let finalHtml = "";
      if (window.marked && window.DOMPurify) {
        finalHtml = DOMPurify.sanitize(marked.parse(accumulatedText));
      } else {
        finalHtml = escapeHtml(accumulatedText).replace(/\n/g, "<br>");
      }
      markdownEl.innerHTML = finalHtml || "No response received.";

      if (toolbarEl) toolbarEl.classList.remove("hidden");

      try { decorateCodeBlocks(aiRow); } catch {}
      initLucideIcons();

      const elapsed = ((performance.now() - startTime) / 1000).toFixed(2);
      appendTerminalLog(`> [LLM] Streaming finished in ${elapsed}s [HTTP 200 OK]`, "success");
      refreshSidebarHistory();

    } else {
      const data = await response.json();
      const elapsed = ((performance.now() - startTime) / 1000).toFixed(2);
      appendTerminalLog(`> [LLM] Response generated in ${elapsed}s [HTTP 200 OK]`, "success");
      appendAIMessage(data.answer || "No response received.", data.sources || [], data.id);
      refreshSidebarHistory();
    }

  } catch (err) {
    console.error("[BRAIN AI] Submission error:", err);
    appendTerminalLog(`> [ERR] Generation failed: ${err.message}`, "err");
    appendErrorMessage(err.message || "An error occurred while connecting to the AI model.");
    showToast(err.message || "Request failed", "error");
  } finally {
    setGeneratingState(false);
    scrollToBottom();
    if (textarea) textarea.focus();
  }
}

function setGeneratingState(generating) {
  isGenerating = generating;
  const thinking = document.getElementById("thinkingIndicator");
  const sendBtn = document.getElementById("sendBtn");
  const textarea = document.getElementById("chatTextarea");

  if (thinking) thinking.classList.toggle("hidden", !generating);
  if (sendBtn) sendBtn.disabled = generating;
  if (textarea) textarea.disabled = generating;
}

function appendUserMessage(text) {
  const stream = document.getElementById("messagesStream");
  if (!stream) return;

  const row = document.createElement("div");
  row.className = "msg-row msg-user";
  row.innerHTML = `<div class="msg-bubble">${escapeHtml(text)}</div>`;
  stream.appendChild(row);
}

function buildSourcesAccordionHtml(sources) {
  if (!sources || sources.length === 0) return "";

  let itemsHtml = "";
  sources.forEach((src) => {
    const relBadge = src.relevance_percent ? `<span class="source-rel-badge">${src.relevance_percent}% match</span>` : "";
    itemsHtml += `
      <div class="source-item-card">
        <div class="source-item-header">
          <span class="source-item-doc"><i data-lucide="file-text"></i> ${escapeHtml(src.filename || src.title || 'Document')} (p. ${src.page || '?'})</span>
          ${relBadge}
        </div>
        <p class="source-item-text">"${escapeHtml(src.text || '')}"</p>
      </div>
    `;
  });

  return `
    <div class="rag-sources-accordion" id="sourcesAcc_${Date.now()}">
      <button type="button" class="sources-toggle-btn" onclick="toggleSourcesAccordion(this)">
        <div class="sources-btn-left">
          <i data-lucide="layers"></i>
          <span>Sources used (${sources.length})</span>
        </div>
        <i data-lucide="chevron-down" class="sources-chevron"></i>
      </button>
      <div class="sources-content-body">
        ${itemsHtml}
      </div>
    </div>
  `;
}

function appendAIMessage(answerText, sources = [], chatId = null) {
  const stream = document.getElementById("messagesStream");
  if (!stream) return;

  const row = document.createElement("div");
  row.className = "msg-row msg-ai";

  // Parse Markdown & sanitize HTML with fallback
  let parsedHtml = "";
  try {
    if (window.marked && window.DOMPurify) {
      parsedHtml = DOMPurify.sanitize(marked.parse(answerText));
    } else {
      parsedHtml = escapeHtml(answerText).replace(/\n/g, "<br>");
    }
  } catch (parseErr) {
    console.warn("[BRAIN AI] Markdown parsing fallback:", parseErr);
    parsedHtml = escapeHtml(answerText).replace(/\n/g, "<br>");
  }

  const sourcesHtml = buildSourcesAccordionHtml(sources);

  row.innerHTML = `
    <div class="gemini-sparkle-badge pulse-glow" title="Gemini AI (Ollama)">
      <i data-lucide="sparkles"></i>
    </div>
    <div class="msg-content-wrap">
      <div class="msg-markdown">${parsedHtml}</div>
      ${sourcesHtml}
      <div class="msg-actions-toolbar">
        <button type="button" class="btn-action-tool" onclick="copyResponseText(this)" title="Copy response">
          <i data-lucide="copy"></i>
          <span>Copy</span>
        </button>
        <button type="button" class="btn-action-tool" onclick="handleFeedback(this, 'up')" title="Good response">
          <i data-lucide="thumbs-up"></i>
        </button>
        <button type="button" class="btn-action-tool" onclick="handleFeedback(this, 'down')" title="Poor response">
          <i data-lucide="thumbs-down"></i>
        </button>
        <button type="button" class="btn-action-tool" onclick="regenerateLastResponse()" title="Regenerate answer">
          <i data-lucide="rotate-cw"></i>
          <span>Regenerate</span>
        </button>
      </div>
    </div>
  `;

  stream.appendChild(row);

  // Apply code headers & highlight
  try {
    decorateCodeBlocks(row);
  } catch (codeErr) {
    console.warn("[BRAIN AI] Code highlight error:", codeErr);
  }
  try {
    initLucideIcons();
  } catch (iconErr) {
    console.warn("[BRAIN AI] Lucide icon error:", iconErr);
  }
}

function appendErrorMessage(errorMsg) {
  const stream = document.getElementById("messagesStream");
  if (!stream) return;

  const row = document.createElement("div");
  row.className = "msg-row msg-ai";
  row.innerHTML = `
    <div class="gemini-sparkle-badge" style="background:#EF4444;">
      <i data-lucide="alert-triangle"></i>
    </div>
    <div class="msg-content-wrap">
      <div class="msg-markdown" style="color:#EF4444;">
        <p><strong>Request Error:</strong> ${escapeHtml(errorMsg)}</p>
      </div>
    </div>
  `;
  stream.appendChild(row);
  initLucideIcons();
}

// ==================== CODE BLOCKS & COPY ====================
function decorateCodeBlocks(container) {
  const preElements = container.querySelectorAll("pre");
  preElements.forEach((pre) => {
    const code = pre.querySelector("code");
    if (!code) return;

    if (window.hljs) {
      window.hljs.highlightElement(code);
    }

    // Determine language from class
    let lang = "code";
    code.classList.forEach((cls) => {
      if (cls.startsWith("language-")) {
        lang = cls.replace("language-", "");
      }
    });

    // Check if header already exists
    if (!pre.querySelector(".code-header-bar")) {
      const header = document.createElement("div");
      header.className = "code-header-bar";
      header.innerHTML = `
        <span>${escapeHtml(lang)}</span>
        <button type="button" class="btn-copy-code" onclick="copyCodeSnippet(this)">
          <i data-lucide="copy"></i> Copy code
        </button>
      `;
      pre.insertBefore(header, code);
    }
  });
}

function copyCodeSnippet(btn) {
  const pre = btn.closest("pre");
  if (!pre) return;
  const code = pre.querySelector("code");
  if (!code) return;

  navigator.clipboard.writeText(code.innerText).then(() => {
    btn.innerHTML = `<i data-lucide="check"></i> Copied!`;
    initLucideIcons();
    setTimeout(() => {
      btn.innerHTML = `<i data-lucide="copy"></i> Copy code`;
      initLucideIcons();
    }, 2000);
  });
}

function copyResponseText(btn) {
  const wrap = btn.closest(".msg-content-wrap");
  if (!wrap) return;
  const markdown = wrap.querySelector(".msg-markdown");
  if (!markdown) return;

  navigator.clipboard.writeText(markdown.innerText).then(() => {
    const originalText = btn.innerHTML;
    btn.innerHTML = `<i data-lucide="check"></i> Copied!`;
    initLucideIcons();
    setTimeout(() => {
      btn.innerHTML = originalText;
      initLucideIcons();
    }, 2000);
  });
}

function handleFeedback(btn, type) {
  const toolbar = btn.closest(".msg-actions-toolbar");
  if (!toolbar) return;
  toolbar.querySelectorAll(".btn-action-tool").forEach(b => {
    if (b.title && b.title.includes("response")) b.classList.remove("active-feedback");
  });
  btn.classList.add("active-feedback");
  showToast(type === "up" ? "Thank you for your feedback!" : "Feedback noted. We'll improve.", "info");
}

function regenerateLastResponse() {
  if (!lastSubmittedQuestion || isGenerating) return;
  const textarea = document.getElementById("chatTextarea");
  if (textarea) {
    textarea.value = lastSubmittedQuestion;
    handleChatSubmit(new Event("submit"));
  }
}

function toggleSourcesAccordion(btn) {
  const accordion = btn.closest(".rag-sources-accordion");
  if (accordion) {
    accordion.classList.toggle("expanded");
  }
}

function scrollToBottom() {
  const container = document.getElementById("chatMessages");
  if (container) {
    container.scrollTo({ top: container.scrollHeight, behavior: "smooth" });
  }
}

// ==================== SUGGESTION CARDS ====================
function triggerSuggestion(promptText) {
  const textarea = document.getElementById("chatTextarea");
  if (!textarea) return;
  textarea.value = promptText;
  autoResizeTextarea(textarea);
  handleChatSubmit(new Event("submit"));
}

// ==================== CHAT HISTORY MANAGEMENT ====================
function startNewChat() {
  const stream = document.getElementById("messagesStream");
  const welcome = document.getElementById("welcomeScreen");
  const textarea = document.getElementById("chatTextarea");

  if (stream) stream.innerHTML = "";
  if (welcome) welcome.classList.remove("hidden");
  if (textarea) {
    textarea.value = "";
    autoResizeTextarea(textarea);
    textarea.focus();
  }

  // Clear active state on sidebar items
  document.querySelectorAll(".history-item").forEach(item => item.classList.remove("active"));
  toggleSidebar(false);
}

async function loadConversation(chatId) {
  try {
    const response = await fetch(`/api/conversations/${chatId}`);
    const data = await response.json();

    if (!response.ok || data.error) {
      throw new Error(data.error || "Could not load conversation.");
    }

    const stream = document.getElementById("messagesStream");
    const welcome = document.getElementById("welcomeScreen");

    if (stream) stream.innerHTML = "";
    if (welcome) welcome.classList.add("hidden");

    appendUserMessage(data.question);
    appendAIMessage(data.answer, data.sources || [], data.id);

    // Mark active in sidebar
    document.querySelectorAll(".history-item").forEach(item => {
      item.classList.toggle("active", item.getAttribute("data-id") == chatId);
    });

    toggleSidebar(false);
    scrollToBottom();

  } catch (err) {
    showToast("Error loading conversation: " + err.message, "error");
  }
}

async function deleteConversation(e, chatId) {
  e.stopPropagation();
  if (!confirm("Delete this conversation?")) return;

  try {
    const response = await fetch(`/api/conversations/${chatId}`, { method: "DELETE" });
    const data = await response.json();

    if (!response.ok || data.error) {
      throw new Error(data.error || "Could not delete conversation.");
    }

    // Remove from DOM
    const item = document.querySelector(`.history-item[data-id="${chatId}"]`);
    if (item) item.remove();

    showToast("Conversation deleted.", "info");
    checkHistorySectionsEmpty();

  } catch (err) {
    showToast("Delete failed: " + err.message, "error");
  }
}

async function refreshSidebarHistory() {
  try {
    const response = await fetch("/api/conversations");
    const data = await response.json();
    if (!response.ok || !data.grouped) return;

    renderHistoryGroup("listToday", "sectionToday", data.grouped.today || []);
    renderHistoryGroup("listPrevious7Days", "sectionPrevious7Days", data.grouped.previous_7_days || []);
    renderHistoryGroup("listOlder", "sectionOlder", data.grouped.older || []);

    checkHistorySectionsEmpty();
    initLucideIcons();
  } catch {
    // Non-blocking
  }
}

function renderHistoryGroup(listId, sectionId, items) {
  const list = document.getElementById(listId);
  const section = document.getElementById(sectionId);
  if (!list || !section) return;

  list.innerHTML = "";
  if (items.length === 0) {
    section.style.display = "none";
    return;
  }

  section.style.display = "block";
  items.forEach(chat => {
    const li = document.createElement("li");
    li.className = "history-item";
    li.setAttribute("data-id", chat.id);
    li.onclick = () => loadConversation(chat.id);
    li.innerHTML = `
      <i data-lucide="message-square" class="item-icon"></i>
      <span class="item-text" title="${escapeHtml(chat.question)}">${escapeHtml(chat.question)}</span>
      <button type="button" class="item-delete-btn" onclick="deleteConversation(event, ${chat.id})" title="Delete conversation">
        <i data-lucide="trash-2"></i>
      </button>
    `;
    list.appendChild(li);
  });
}

function filterHistory(query) {
  const clearBtn = document.getElementById("searchClearBtn");
  if (clearBtn) clearBtn.classList.toggle("hidden", !query);

  const q = query.toLowerCase().trim();
  const items = document.querySelectorAll(".history-item");

  items.forEach(item => {
    const text = item.querySelector(".item-text")?.textContent.toLowerCase() || "";
    item.style.display = text.includes(q) ? "flex" : "none";
  });

  checkHistorySectionsEmpty();
}

function clearHistorySearch() {
  const input = document.getElementById("historySearchInput");
  if (input) {
    input.value = "";
    filterHistory("");
  }
}

function checkHistorySectionsEmpty() {
  const sections = ["sectionToday", "sectionPrevious7Days", "sectionOlder"];
  let anyVisible = false;

  sections.forEach(secId => {
    const sec = document.getElementById(secId);
    if (sec) {
      const visibleItems = sec.querySelectorAll(".history-item:not([style*='display: none'])");
      if (visibleItems.length === 0) {
        sec.style.display = "none";
      } else {
        sec.style.display = "block";
        anyVisible = true;
      }
    }
  });

  const empty = document.getElementById("historyEmpty");
  if (empty) empty.classList.toggle("hidden", anyVisible);
}

async function confirmClearHistory() {
  if (!confirm("Are you sure you want to permanently clear all conversation history from Neon PostgreSQL?")) return;

  try {
    const res = await fetch("/api/conversations/clear", { method: "POST" });
    const data = await res.json();
    if (!res.ok || data.error) throw new Error(data.error || "Failed to clear");

    startNewChat();
    refreshSidebarHistory();
    closeSettingsModal();
    showToast("All chat history has been cleared.", "success");
  } catch (err) {
    showToast(err.message, "error");
  }
}

// ==================== ADMIN TAB MANAGEMENT ====================
function switchAdminTab(tabName, linkEl) {
  // Update links
  document.querySelectorAll(".admin-nav-link").forEach(l => l.classList.remove("active"));
  if (linkEl) {
    linkEl.classList.add("active");
  } else {
    const targetLink = document.querySelector(`.admin-nav-link[href="#${tabName}"]`);
    if (targetLink) targetLink.classList.add("active");
  }

  // Update Panes
  document.querySelectorAll(".admin-tab-pane").forEach(pane => pane.classList.remove("active"));
  const targetPane = document.getElementById("tab" + tabName.charAt(0).toUpperCase() + tabName.slice(1));
  if (targetPane) targetPane.classList.add("active");

  // Update header text
  const titles = {
    overview: ["Executive Overview", "Real-time repository statistics and document intelligence status."],
    documents: ["Document Repository", "Manage ingested enterprise PDF documents and vector indexes."],
    upload: ["Document Ingestion", "Upload, chunk, and embed PDFs directly into PostgreSQL pgvector."],
    history: ["Audit History", "Log of user inquiries and grounded generation results."],
    infrastructure: ["System Health", "Diagnostics of cloud PostgreSQL, pgvector, and Ollama."]
  };

  const titleEl = document.getElementById("adminSectionTitle");
  const subEl = document.getElementById("adminSectionSub");
  if (titleEl && titles[tabName]) titleEl.textContent = titles[tabName][0];
  if (subEl && titles[tabName]) subEl.textContent = titles[tabName][1];

  initLucideIcons();
}

function filterDocumentTable(query) {
  const q = query.toLowerCase().trim();
  const rows = document.querySelectorAll("#documentsTable tbody tr");
  rows.forEach(r => {
    const text = r.textContent.toLowerCase();
    r.style.display = text.includes(q) ? "" : "none";
  });
}

// ==================== DRAG & DROP UPLOAD (QUICK & FULL) ====================
function initQuickDropZone() {
  const dropZone = document.getElementById("adminQuickDropZone");
  const fileInput = document.getElementById("adminQuickFileInput");
  const preview = document.getElementById("adminQuickFilePreview");
  const nameEl = document.getElementById("adminQuickFileName");
  const sizeEl = document.getElementById("adminQuickFileSize");

  if (!dropZone || !fileInput) return;

  dropZone.addEventListener("click", () => fileInput.click());

  ["dragenter", "dragover"].forEach(evt => {
    dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropZone.classList.add("dragover");
    });
  });

  ["dragleave", "drop"].forEach(evt => {
    dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropZone.classList.remove("dragover");
    });
  });

  dropZone.addEventListener("drop", (e) => {
    if (e.dataTransfer.files.length > 0) {
      fileInput.files = e.dataTransfer.files;
      showQuickPreview(fileInput.files[0]);
    }
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files.length > 0) {
      showQuickPreview(fileInput.files[0]);
    }
  });

  function showQuickPreview(file) {
    if (!file) return;
    if (nameEl) nameEl.textContent = file.name;
    if (sizeEl) sizeEl.textContent = formatBytes(file.size);
    if (preview) preview.classList.remove("hidden");
  }
}

async function submitQuickUpload() {
  const fileInput = document.getElementById("adminQuickFileInput");
  const btn = document.getElementById("adminQuickUploadBtn");
  const progress = document.getElementById("adminUploadProgress");
  const bar = document.getElementById("adminProgressBar");
  const text = document.getElementById("adminProgressText");

  if (!fileInput || !fileInput.files[0]) {
    showToast("Please choose a PDF file first.", "error");
    return;
  }

  const file = fileInput.files[0];
  const formData = new FormData();
  formData.append("file", file);

  if (btn) btn.disabled = true;
  if (progress) progress.classList.remove("hidden");
  if (bar) bar.style.width = "40%";
  if (text) text.textContent = "Extracting text with PyMuPDF...";

  try {
    if (bar) bar.style.width = "75%";
    if (text) text.textContent = "Generating 768d embeddings with nomic-embed-text...";

    const res = await fetch("/api/upload", {
      method: "POST",
      body: formData
    });

    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.error || "Upload failed");
    }

    if (bar) bar.style.width = "100%";
    if (text) text.textContent = "Ingestion Complete!";

    showToast(data.message || `Ingested ${file.name}!`, "success");
    setTimeout(() => window.location.reload(), 1200);

  } catch (err) {
    showToast(err.message, "error");
    if (btn) btn.disabled = false;
    if (progress) progress.classList.add("hidden");
  }
}

function initFullDropZone() {
  const dropZone = document.getElementById("fullDropZone");
  const fileInput = document.getElementById("fullFileInput");
  const preview = document.getElementById("fullFileDetails");
  const nameEl = document.getElementById("fullFileName");
  const sizeEl = document.getElementById("fullFileSize");

  if (!dropZone || !fileInput) return;

  dropZone.addEventListener("click", () => fileInput.click());

  ["dragenter", "dragover"].forEach(evt => {
    dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropZone.classList.add("dragover");
    });
  });

  ["dragleave", "drop"].forEach(evt => {
    dropZone.addEventListener(evt, (e) => {
      e.preventDefault();
      dropZone.classList.remove("dragover");
    });
  });

  dropZone.addEventListener("drop", (e) => {
    if (e.dataTransfer.files.length > 0) {
      fileInput.files = e.dataTransfer.files;
      if (nameEl) nameEl.textContent = fileInput.files[0].name;
      if (sizeEl) sizeEl.textContent = formatBytes(fileInput.files[0].size);
      if (preview) preview.classList.remove("hidden");
    }
  });

  fileInput.addEventListener("change", () => {
    if (fileInput.files.length > 0) {
      if (nameEl) nameEl.textContent = fileInput.files[0].name;
      if (sizeEl) sizeEl.textContent = formatBytes(fileInput.files[0].size);
      if (preview) preview.classList.remove("hidden");
    }
  });
}

function resetFullUpload() {
  const fileInput = document.getElementById("fullFileInput");
  const preview = document.getElementById("fullFileDetails");
  if (fileInput) fileInput.value = "";
  if (preview) preview.classList.add("hidden");
}

// ==================== MODALS ====================
function openSettingsModal() {
  const modal = document.getElementById("settingsModal");
  if (modal) {
    modal.classList.remove("hidden");
    initLucideIcons();
  }
}

function closeSettingsModal() {
  const modal = document.getElementById("settingsModal");
  if (modal) {
    modal.classList.add("hidden");
  }
}

// ==================== TOAST SYSTEM ====================
function showToast(message, type = "info") {
  const container = document.getElementById("toastContainer");
  if (!container) return;

  const iconName = type === "success" ? "check-circle" : (type === "error" ? "alert-circle" : "info");

  const toast = document.createElement("div");
  toast.className = `toast toast-${type}`;
  toast.innerHTML = `
    <i data-lucide="${iconName}"></i>
    <span class="toast-text">${escapeHtml(message)}</span>
    <button class="toast-close" onclick="this.parentElement.remove()" aria-label="Close">×</button>
  `;

  container.appendChild(toast);
  initLucideIcons();

  setTimeout(() => {
    toast.style.opacity = "0";
    toast.style.transform = "translateX(100%)";
    toast.style.transition = "all 0.3s ease";
    setTimeout(() => toast.remove(), 300);
  }, 4500);
}

// ==================== UTILITIES ====================
function escapeHtml(str) {
  if (!str) return "";
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#039;");
}

function formatBytes(bytes) {
  if (!bytes) return "0 Bytes";
  const k = 1024;
  const sizes = ["Bytes", "KB", "MB", "GB"];
  const i = Math.floor(Math.log(bytes) / Math.log(k));
  return parseFloat((bytes / Math.pow(k, i)).toFixed(1)) + " " + sizes[i];
}


// ==========================================================================
// GEMINI THEME & OLLAMA LIVE TERMINAL ENGINE
// ==========================================================================

function toggleOllamaTerminal(forceState) {
  const drawer = document.getElementById("ollamaTerminalDrawer");
  if (!drawer) return;
  if (typeof forceState === "boolean") {
    drawer.classList.toggle("hidden", !forceState);
  } else {
    drawer.classList.toggle("hidden");
  }
  if (!drawer.classList.contains("hidden")) {
    scrollTerminalToBottom();
  }
  initLucideIcons();
}

function appendTerminalLog(message, type = "info") {
  const body = document.getElementById("terminalConsoleBody");
  if (!body) return;
  const now = new Date();
  const timeStr = now.toTimeString().split(" ")[0];
  const line = document.createElement("div");
  line.className = `term-line term-${type}`;
  line.textContent = `[${timeStr}] ${message}`;
  body.appendChild(line);
  scrollTerminalToBottom();
}

function scrollTerminalToBottom() {
  const body = document.getElementById("terminalConsoleBody");
  if (body) body.scrollTop = body.scrollHeight;
}

function clearTerminalLogs() {
  const body = document.getElementById("terminalConsoleBody");
  if (body) {
    body.innerHTML = `
      <div class="term-line term-dim"># Terminal cleared</div>
      <div class="term-line term-success">[OK] Ollama bridge active at http://localhost:11434</div>
    `;
  }
}

async function pingOllamaServer() {
  appendTerminalLog("Pinging Ollama server & checking system health...", "dim");
  const start = performance.now();
  try {
    const res = await fetch("/api/health");
    const data = await res.json();
    const elapsed = Math.round(performance.now() - start);
    if (data.ollama && data.ollama.running) {
      appendTerminalLog(`[PONG] Ollama is active (${elapsed}ms latency)`, "success");
      appendTerminalLog(`[PONG] Loaded LLM: ${data.models.llm.name} | Embed: ${data.models.embed.name}`, "cyan");
      showToast(`Ollama connected (${elapsed}ms)!`, "success");
    } else {
      appendTerminalLog(`[WARN] Ollama unreachable: ${data.ollama.message}`, "warn");
      showToast("Cannot reach Ollama", "error");
    }
  } catch (err) {
    appendTerminalLog(`[ERR] Ping failed: ${err.message}`, "err");
    showToast("Ping failed: " + err.message, "error");
  }
}

// ==================== PROMPT BAR DIRECT PDF UPLOAD ====================
async function handlePromptBarUpload(input) {
  if (!input || !input.files || !input.files[0]) return;
  const file = input.files[0];
  if (!file.name.toLowerCase().endsWith(".pdf")) {
    showToast("Please select a PDF document.", "error");
    return;
  }

  const pill = document.getElementById("promptUploadPill");
  const textEl = document.getElementById("promptUploadText");
  const docCounter = document.getElementById("docCounterText");

  if (pill) pill.classList.remove("hidden");
  if (textEl) textEl.textContent = `Ingesting "${file.name}" into pgvector...`;

  appendTerminalLog(`[UPLOAD] Selected file: "${file.name}" (${(file.size / 1024).toFixed(1)} KB)`, "dim");
  appendTerminalLog(`[RAG] Extracting pages & generating 768d embeddings with nomic-embed-text...`, "info");

  const formData = new FormData();
  formData.append("file", file);

  try {
    const res = await fetch("/api/upload", {
      method: "POST",
      body: formData
    });
    const data = await res.json();
    if (!res.ok || data.error) {
      throw new Error(data.error || "Upload failed");
    }

    appendTerminalLog(`[OK] Successfully indexed: ${data.message || file.name}`, "success");
    showToast(data.message || `Ingested "${file.name}"!`, "success");

    // Update document counter pill in header
    if (docCounter) {
      try {
        const docsRes = await fetch("/api/documents");
        const docsData = await docsRes.json();
        if (docsData.documents) {
          docCounter.textContent = `${docsData.documents.length} Document${docsData.documents.length !== 1 ? 's' : ''}`;
        }
      } catch {}
    }

  } catch (err) {
    appendTerminalLog(`[ERR] Document ingestion failed: ${err.message}`, "err");
    showToast(err.message, "error");
  } finally {
    if (pill) pill.classList.add("hidden");
    input.value = "";
    initLucideIcons();
  }
}

function updateSendButtonState() {
  const textarea = document.getElementById("chatTextarea");
  const sendBtn = document.getElementById("sendBtn");
  if (!textarea || !sendBtn) return;
  const hasText = textarea.value.trim().length > 0;
  sendBtn.classList.toggle("active", hasText);
}
