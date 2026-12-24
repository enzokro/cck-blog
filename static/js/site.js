/* enzokro.dev progressive client enhancements */
(function () {
  function applyTheme(theme) {
    const html = document.documentElement;
    const isDark = theme === "dark";
    html.classList.toggle("dark", isDark);
    html.dataset.theme = theme;
    const btn = document.getElementById("theme-toggle-btn");
    if (btn) {
      btn.textContent = isDark ? "☀" : "☾";
      btn.setAttribute("aria-label", isDark ? "Switch to light mode" : "Switch to dark mode");
      btn.setAttribute("title", isDark ? "Switch to light mode" : "Switch to dark mode");
    }
    const iframe = document.querySelector("iframe.utterances-frame");
    if (iframe && iframe.contentWindow) {
      iframe.contentWindow.postMessage(
        { type: "set-theme", theme: isDark ? "github-dark" : "github-light" },
        "https://utteranc.es"
      );
    }
  }

  function initialTheme() {
    try {
      const saved = localStorage.getItem("enzokro-theme");
      if (saved === "dark" || saved === "light") return saved;
    } catch (e) {}
    return window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches
      ? "dark"
      : "light";
  }

  applyTheme(initialTheme());

  window.addEventListener("DOMContentLoaded", function () {
    applyTheme(initialTheme());

    // 1. Dark/light toggle
    const themeBtn = document.getElementById("theme-toggle-btn");
    if (themeBtn) {
      themeBtn.addEventListener("click", function () {
        const next = document.documentElement.classList.contains("dark") ? "light" : "dark";
        try {
          localStorage.setItem("enzokro-theme", next);
        } catch (e) {}
        applyTheme(next);
      });
    }

    // 2. Reading progress bar on article pages
    const progressEl = document.getElementById("reading-progress");
    const articleEl = document.querySelector("[data-article='true']");
    if (progressEl && articleEl) {
      const updateProgress = function () {
        const rect = articleEl.getBoundingClientRect();
        const total = Math.max(1, articleEl.offsetHeight - window.innerHeight * 0.6);
        const passed = Math.min(total, Math.max(0, -rect.top));
        progressEl.style.width = ((passed / total) * 100).toFixed(1) + "%";
      };
      window.addEventListener("scroll", updateProgress, { passive: true });
      updateProgress();
    }

    // 3. Wrap article code blocks with clean header bars & ASCII diagrams as calm figure frames
    document.querySelectorAll(".article-prose pre").forEach(function (pre) {
      if (pre.closest(".nb-output-card")) return;
      if (pre.parentElement && (pre.parentElement.classList.contains("code-block-wrap") || pre.parentElement.classList.contains("diagram-block"))) return;
      if (!pre.textContent || !pre.textContent.trim()) return;

      const codeEl = pre.querySelector("code");
      if (codeEl && codeEl.lastChild && codeEl.lastChild.nodeType === Node.TEXT_NODE) {
        // Trim stray trailing newline without disturbing syntax-highlighting spans
        codeEl.lastChild.nodeValue = codeEl.lastChild.nodeValue.replace(/\n+$/, "");
      }

      const blockKind = pre.getAttribute("data-block-kind");
      if (blockKind === "diagram") {
        const diagWrap = document.createElement("div");
        diagWrap.className = "diagram-block";
        pre.parentNode.insertBefore(diagWrap, pre);
        diagWrap.appendChild(pre);
        const updateDiagScroll = function () {
          const overflows = pre.scrollWidth > pre.clientWidth + 4 && pre.scrollLeft + pre.clientWidth < pre.scrollWidth - 4;
          diagWrap.classList.toggle("has-scroll", overflows);
        };
        pre.addEventListener("scroll", updateDiagScroll, { passive: true });
        window.addEventListener("resize", updateDiagScroll, { passive: true });
        updateDiagScroll();
        return;
      }

      let langLabel = blockKind === "text" ? "output" : "code";
      if (codeEl) {
        const match = codeEl.className.match(/language-([a-z0-9_+-]+)/i);
        if (match && match[1] !== "text" && match[1] !== "plain") langLabel = match[1];
      }

      const wrap = document.createElement("div");
      wrap.className = "code-block-wrap";

      const header = document.createElement("div");
      header.className = "code-block-header";

      const langSpan = document.createElement("span");
      langSpan.className = "code-lang";
      langSpan.textContent = langLabel;

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "copy-code-btn";
      copyBtn.textContent = "Copy";
      copyBtn.addEventListener("click", function () {
        const text = codeEl ? codeEl.innerText : pre.innerText;
        navigator.clipboard.writeText(text).then(function () {
          copyBtn.textContent = "Copied";
          setTimeout(function () {
            copyBtn.textContent = "Copy";
          }, 1500);
        });
      });

      header.appendChild(langSpan);
      header.appendChild(copyBtn);

      pre.parentNode.insertBefore(wrap, pre);
      wrap.appendChild(header);
      wrap.appendChild(pre);
    });

    // Subtle right-edge scroll cue for overflowing tables on narrow viewports
    document.querySelectorAll(".table-scroll").forEach(function (box) {
      const updateTableScroll = function () {
        const overflows = box.scrollWidth > box.clientWidth + 4 && box.scrollLeft + box.clientWidth < box.scrollWidth - 4;
        box.classList.toggle("has-scroll", overflows);
      };
      box.addEventListener("scroll", updateTableScroll, { passive: true });
      window.addEventListener("resize", updateTableScroll, { passive: true });
      updateTableScroll();
    });

    // 4. Share "Copy link" button
    document.querySelectorAll("[data-copy-url]").forEach(function (btn) {
      btn.addEventListener("click", function () {
        const url = btn.getAttribute("data-copy-url");
        if (!url) return;
        navigator.clipboard.writeText(url).then(function () {
          const orig = btn.textContent;
          btn.textContent = "Copied ✓";
          setTimeout(function () {
            btn.textContent = orig;
          }, 1600);
        });
      });
    });

    // 5. Instant article filter + "/" keyboard shortcut
    const searchInput = document.getElementById("article-search");
    const listEl = document.getElementById("article-list");
    const emptyEl = document.getElementById("search-empty-state");
    if (searchInput && listEl) {
      const cards = Array.from(listEl.querySelectorAll(".post-card-link"));
      const runFilter = function () {
        const q = searchInput.value.trim().toLowerCase();
        const terms = q ? q.split(/\s+/) : [];
        let visible = 0;
        cards.forEach(function (card) {
          const hay = card.getAttribute("data-search") || "";
          const match = terms.every(function (t) {
            return hay.indexOf(t) !== -1;
          });
          card.classList.toggle("hidden", !match);
          if (match) visible++;
        });
        if (emptyEl) {
          emptyEl.classList.toggle("hidden", visible > 0 || cards.length === 0);
        }
      };
      searchInput.addEventListener("input", runFilter);

      document.addEventListener("keydown", function (e) {
        if (
          e.key === "/" &&
          document.activeElement !== searchInput &&
          !/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)
        ) {
          e.preventDefault();
          searchInput.focus();
        } else if (e.key === "Escape" && document.activeElement === searchInput) {
          searchInput.value = "";
          runFilter();
          searchInput.blur();
        }
      });
    }

    // 6. Deterministic sticky TOC scroll-spy (with auto-scrolling long rails)
    const tocSidebar = document.querySelector(".toc-sidebar");
    const tocLinks = Array.from(document.querySelectorAll(".toc-sidebar .toc-link"));
    if (tocLinks.length > 0) {
      const pairs = tocLinks
        .map(function (link) {
          const id = (link.getAttribute("href") || "").slice(1);
          const el = id ? document.getElementById(id) : null;
          return el ? { link: link, el: el } : null;
        })
        .filter(Boolean);

      let ticking = false;
      let lastActiveIdx = -1;
      const updateActiveToc = function () {
        ticking = false;
        if (pairs.length === 0) return;

        const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 24;
        let activeIdx = 0;
        if (atBottom) {
          activeIdx = pairs.length - 1;
        } else {
          const offset = 130;
          for (let i = 0; i < pairs.length; i++) {
            if (pairs[i].el.getBoundingClientRect().top <= offset) {
              activeIdx = i;
            } else {
              break;
            }
          }
        }
        pairs.forEach(function (pair, idx) {
          pair.link.classList.toggle("active", idx === activeIdx);
        });
        if (tocSidebar && activeIdx !== lastActiveIdx) {
          lastActiveIdx = activeIdx;
          const activeLink = pairs[activeIdx].link;
          const linkTop = activeLink.offsetTop;
          const linkBottom = linkTop + activeLink.offsetHeight;
          const viewTop = tocSidebar.scrollTop;
          const viewBottom = viewTop + tocSidebar.clientHeight;
          if (linkTop < viewTop + 36) {
            tocSidebar.scrollTop = Math.max(0, linkTop - 36);
          } else if (linkBottom > viewBottom - 36) {
            tocSidebar.scrollTop = linkBottom - tocSidebar.clientHeight + 36;
          }
        }
      };

      const onScroll = function () {
        if (!ticking) {
          ticking = true;
          window.requestAnimationFrame(updateActiveToc);
        }
      };

      window.addEventListener("scroll", onScroll, { passive: true });
      updateActiveToc();
    }

    // 7. Utterances comments synced with active theme + graceful fallback
    const commentsHost = document.getElementById("utterances-container");
    const commentsFallback = document.getElementById("comments-fallback");
    if (commentsHost && !commentsHost.dataset.loaded) {
      commentsHost.dataset.loaded = "true";
      const repo = commentsHost.dataset.repo;
      if (repo) {
        if (commentsFallback) {
          window.addEventListener("message", function (event) {
            if (event.origin === "https://utteranc.es") {
              commentsFallback.classList.add("hidden");
            }
          });
        }
        const s = document.createElement("script");
        s.src = "https://utteranc.es/client.js";
        s.setAttribute("repo", repo);
        s.setAttribute("issue-term", "pathname");
        s.setAttribute(
          "theme",
          document.documentElement.classList.contains("dark") ? "github-dark" : "github-light"
        );
        s.setAttribute("crossorigin", "anonymous");
        s.async = true;
        commentsHost.appendChild(s);
      }
    }
  });
})();
