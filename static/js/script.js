/* Shared frontend utilities for AI Study Buddy & Exam Helper */

(function () {
    "use strict";

    function getTheme() {
        return document.documentElement.getAttribute("data-theme") || "light";
    }

    function applyTheme(theme) {
        var next = theme === "dark" ? "dark" : "light";
        document.documentElement.setAttribute("data-theme", next);
        try {
            localStorage.setItem("ai_study_buddy_theme", next);
        } catch (e) {}
        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.setAttribute("aria-pressed", next === "dark" ? "true" : "false");
        });
    }

    function initThemeToggle() {
        applyTheme(getTheme());
        document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                applyTheme(getTheme() === "dark" ? "light" : "dark");
            });
        });
    }

    function getCsrfToken() {
        var meta = document.querySelector('meta[name="csrf-token"]');
        return meta ? meta.getAttribute("content") : "";
    }

    function escapeHtml(value) {
        if (value === null || value === undefined) return "";
        return String(value)
            .replace(/&/g, "&amp;")
            .replace(/</g, "&lt;")
            .replace(/>/g, "&gt;")
            .replace(/"/g, "&quot;")
            .replace(/'/g, "&#39;");
    }

    function showToast(message, type) {
        var container = document.getElementById("toastContainer");
        if (!container) return;
        var toast = document.createElement("div");
        toast.className = "toast toast-" + (type || "info");
        toast.textContent = message;
        container.appendChild(toast);
        requestAnimationFrame(function () {
            toast.classList.add("show");
        });
        setTimeout(function () {
            toast.classList.remove("show");
            setTimeout(function () {
                if (toast.parentNode) toast.parentNode.removeChild(toast);
            }, 250);
        }, 3600);
    }

    async function apiFetch(url, options) {
        var opts = Object.assign({}, options || {});
        var headers = Object.assign({}, opts.headers || {});
        var method = (opts.method || "GET").toUpperCase();

        if (method !== "GET" && method !== "HEAD") {
            headers["X-CSRFToken"] = getCsrfToken();
        }
        if (opts.body && !(opts.body instanceof FormData) && !headers["Content-Type"]) {
            headers["Content-Type"] = "application/json";
        }
        opts.headers = headers;
        opts.credentials = "same-origin";

        var response = await fetch(url, opts);
        var contentType = response.headers.get("content-type") || "";
        var data = contentType.indexOf("application/json") !== -1 ? await response.json() : {};

        if (response.status === 401 && url.indexOf("/api/auth/") === -1) {
            window.location.href = "/login";
            throw new Error(data.error || "Session expired. Please log in again.");
        }
        if (!response.ok) {
            throw new Error(data.error || ("Request failed (" + response.status + ")"));
        }
        return data;
    }

    function formatInlineMarkdown(escapedText) {
        return escapedText
            .replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>")
            .replace(/`([^`]+)`/g, "<code>$1</code>");
    }

    function renderMarkdownSimple(markdownText) {
        var lines = String(markdownText || "").replace(/\r\n/g, "\n").split("\n");
        var html = [];
        var inList = false;

        function closeList() {
            if (inList) {
                html.push("</ul>");
                inList = false;
            }
        }

        lines.forEach(function (rawLine) {
            var line = rawLine.trim();
            if (!line) {
                closeList();
                return;
            }
            if (line.indexOf("### ") === 0) {
                closeList();
                html.push("<h4>" + formatInlineMarkdown(escapeHtml(line.slice(4))) + "</h4>");
            } else if (line.indexOf("## ") === 0) {
                closeList();
                html.push("<h3>" + formatInlineMarkdown(escapeHtml(line.slice(3))) + "</h3>");
            } else if (line.indexOf("# ") === 0) {
                closeList();
                html.push("<h2>" + formatInlineMarkdown(escapeHtml(line.slice(2))) + "</h2>");
            } else if (/^[-*•]\s+/.test(line)) {
                if (!inList) {
                    html.push('<ul class="md-list">');
                    inList = true;
                }
                html.push("<li>" + formatInlineMarkdown(escapeHtml(line.replace(/^[-*•]\s+/, ""))) + "</li>");
            } else if (/^\d+\.\s+/.test(line)) {
                if (!inList) {
                    html.push('<ul class="md-list">');
                    inList = true;
                }
                html.push("<li>" + formatInlineMarkdown(escapeHtml(line)) + "</li>");
            } else {
                closeList();
                html.push("<p>" + formatInlineMarkdown(escapeHtml(line)) + "</p>");
            }
        });
        closeList();
        return html.join("");
    }

    function getLocalTimeGreeting(username) {
        var hour = new Date().getHours();
        var name = username || "Student";
        if (hour >= 5 && hour <= 11) {
            return {
                text: "Good Morning, " + name + "! \u2600\uFE0F",
                period: "morning",
                motivation: "A fresh morning session sets the tone for mastery. Let's make today's study goals count!",
            };
        }
        if (hour >= 12 && hour <= 16) {
            return {
                text: "Good Afternoon, " + name + "! \uD83C\uDF24\uFE0F",
                period: "afternoon",
                motivation: "Your next step towards success starts here. Let's make today's study session productive!",
            };
        }
        if (hour >= 17 && hour <= 20) {
            return {
                text: "Good Evening, " + name + "! \uD83C\uDF06",
                period: "evening",
                motivation: "Great time for focused revision, 2-mark practice, and wrapping up key topics!",
            };
        }
        return {
            text: "Good Night, " + name + "! \uD83C\uDF19",
            period: "night",
            motivation: "Quiet late-hour prep builds real exam confidence. Keep it steady and focused!",
        };
    }

    async function copyText(text, triggerButton) {
        if (!text) {
            showToast("Nothing available to copy yet.", "warning");
            return;
        }
        try {
            if (navigator.clipboard && navigator.clipboard.writeText) {
                await navigator.clipboard.writeText(text);
            } else {
                var ta = document.createElement("textarea");
                ta.value = text;
                ta.style.position = "fixed";
                ta.style.opacity = "0";
                document.body.appendChild(ta);
                ta.select();
                document.execCommand("copy");
                document.body.removeChild(ta);
            }
            showToast("Copied to clipboard!", "success");
            if (triggerButton) {
                var old = triggerButton.textContent;
                triggerButton.textContent = "Copied!";
                setTimeout(function () {
                    triggerButton.textContent = old;
                }, 1500);
            }
        } catch (err) {
            showToast("Could not copy automatically. Please copy manually.", "error");
        }
    }

    function downloadTextFile(filename, text) {
        if (!text) {
            showToast("Nothing available to download yet.", "warning");
            return;
        }
        var blob = new Blob([text], { type: "text/plain;charset=utf-8" });
        var url = URL.createObjectURL(blob);
        var link = document.createElement("a");
        link.href = url;
        link.download = filename;
        document.body.appendChild(link);
        link.click();
        document.body.removeChild(link);
        URL.revokeObjectURL(url);
        showToast("Downloaded " + filename, "success");
    }

    function setButtonLoading(btn, isLoading, loadingLabel) {
        if (!btn) return;
        var label = btn.querySelector(".btn-label");
        var spinner = btn.querySelector(".spinner");
        btn.disabled = isLoading;
        if (spinner) {
            spinner.classList.toggle("hidden", !isLoading);
        }
        if (label && loadingLabel) {
            if (isLoading) {
                btn.dataset.origLabel = label.textContent;
                label.textContent = loadingLabel;
            } else if (btn.dataset.origLabel) {
                label.textContent = btn.dataset.origLabel;
            }
        }
    }

    document.addEventListener("DOMContentLoaded", initThemeToggle);

    window.StudyBuddyUtils = {
        apiFetch: apiFetch,
        escapeHtml: escapeHtml,
        showToast: showToast,
        renderMarkdownSimple: renderMarkdownSimple,
        getLocalTimeGreeting: getLocalTimeGreeting,
        copyText: copyText,
        downloadTextFile: downloadTextFile,
        setButtonLoading: setButtonLoading,
        getCsrfToken: getCsrfToken,
    };
})();
