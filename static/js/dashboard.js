/* Dashboard interactivity for AI Study Buddy (5 Core Modules + Settings) */

(function () {
    "use strict";

    var utils = window.StudyBuddyUtils;

    var state = {
        username: "",
        maxUploadMb: 10,
        isServerless: false,
        materials: [],
        materialTextCache: {},
        notes: [],
        twoMarkQuestions: [],
        latestSummary: null,
        latestTwoMark: null,
        activeQuiz: null,
        lastExtractedText: "",
    };

    var SECTION_META = {
        overview: ["Dashboard", "Study Smarter. Prepare Better. Achieve More."],
        summarizer: ["PDF Upload & AI Summarizer", "Extract PDF text, paste notes, and generate clear study summaries"],
        twomark: ["2-Mark Question Generator", "Concise, examination-oriented short answers organized by subject and unit"],
        mcq: ["MCQ Practice", "Randomized 4-option quizzes with step-by-step navigation and review"],
        performance: ["Learning Performance", "Real scores, subject progress, and recorded learning activities"],
        settings: ["Settings & Profile", "Manage your profile, study preferences, and account security"],
    };

    function switchSection(sectionKey) {
        if (!SECTION_META[sectionKey]) sectionKey = "overview";

        document.querySelectorAll(".module-section").forEach(function (sec) {
            sec.classList.toggle("active", sec.id === "section-" + sectionKey);
        });
        document.querySelectorAll(".sidebar-nav .nav-item").forEach(function (item) {
            item.classList.toggle("active", item.getAttribute("data-section") === sectionKey);
        });

        var meta = SECTION_META[sectionKey];
        var titleEl = document.getElementById("topbarTitle");
        var subEl = document.getElementById("topbarSubtitle");
        if (titleEl) titleEl.textContent = meta[0];
        if (subEl) subEl.textContent = meta[1];

        closeMobileSidebar();

        if (sectionKey === "overview") loadDashboardOverview();
        if (sectionKey === "performance") loadPerformanceOverview();
    }

    function openMobileSidebar() {
        var sb = document.getElementById("appSidebar");
        var ov = document.getElementById("sidebarOverlay");
        if (sb) sb.classList.add("open");
        if (ov) ov.classList.remove("hidden");
    }

    function closeMobileSidebar() {
        var sb = document.getElementById("appSidebar");
        var ov = document.getElementById("sidebarOverlay");
        if (sb) sb.classList.remove("open");
        if (ov) ov.classList.add("hidden");
    }

    function setAlert(elementId, message, type) {
        var el = document.getElementById(elementId);
        if (!el) return;
        if (!message) {
            el.classList.add("hidden");
            el.textContent = "";
        } else {
            el.className = "alert alert-" + (type || "error");
            el.textContent = message;
            el.classList.remove("hidden");
        }
    }

    function updateDisplayedUsername(newName) {
        state.username = newName || "Student";
        var sbName = document.getElementById("sidebarUserName");
        var tbName = document.getElementById("topbarUserName");
        var avatar = document.getElementById("sidebarAvatar");
        if (sbName) sbName.textContent = state.username;
        if (tbName) tbName.textContent = state.username;
        if (avatar) avatar.textContent = state.username.charAt(0).toUpperCase();

        var greeting = utils.getLocalTimeGreeting(state.username);
        var dashHeading = document.getElementById("overviewGreetingHeading");
        if (dashHeading) dashHeading.textContent = greeting.text;
    }

    // =========================================================================
    // Personalized Time-Based Greeting & Welcome Modal
    // =========================================================================

    function initGreetingAndPopup() {
        var appEl = document.getElementById("dashboardApp");
        if (!appEl) return;
        state.username = appEl.getAttribute("data-username") || "Student";
        state.maxUploadMb = parseFloat(appEl.getAttribute("data-max-upload-mb") || "10") || 10;
        state.isServerless = appEl.getAttribute("data-serverless") === "true";
        var showWelcome = appEl.getAttribute("data-show-welcome") === "true";

        var greeting = utils.getLocalTimeGreeting(state.username);

        var dashHeading = document.getElementById("overviewGreetingHeading");
        var dashText = document.getElementById("overviewGreetingText");
        if (dashHeading) dashHeading.textContent = greeting.text;
        if (dashText) dashText.textContent = "Welcome back to AI Study Buddy. " + greeting.motivation;

        var modal = document.getElementById("welcomeModal");
        var continueBtn = document.getElementById("welcomeContinueBtn");
        if (showWelcome && modal) {
            document.getElementById("welcomeModalGreeting").textContent = greeting.text;
            document.getElementById("welcomeModalMotivation").textContent = greeting.motivation;
            modal.classList.remove("hidden");
            requestAnimationFrame(function () {
                modal.classList.add("open");
            });
        }
        if (continueBtn && modal) {
            continueBtn.addEventListener("click", function () {
                modal.classList.remove("open");
                setTimeout(function () {
                    modal.classList.add("hidden");
                }, 200);
            });
        }
    }

    // =========================================================================
    // Module 1: Student Dashboard Overview
    // =========================================================================

    function renderActivitiesList(container, activities) {
        if (!container) return;
        if (!activities || activities.length === 0) {
            container.innerHTML = '<p class="empty-state">No learning activities recorded yet.</p>';
            return;
        }
        container.innerHTML = activities
            .map(function (act) {
                return (
                    '<div class="activity-item">' +
                    '<div class="activity-dot"></div>' +
                    '<div class="activity-body">' +
                    "<strong>" + utils.escapeHtml(act.title) + "</strong>" +
                    '<small class="muted">' +
                    utils.escapeHtml(act.details || act.subject_name) +
                    " &bull; " +
                    utils.escapeHtml(act.created_at) +
                    "</small>" +
                    "</div>" +
                    "</div>"
                );
            })
            .join("");
    }

    function renderSubjectProgressBars(container, subjects) {
        if (!container) return;
        if (!subjects || subjects.length === 0) {
            container.innerHTML = '<p class="empty-state">No subject records yet. Upload a PDF, generate notes, or take an MCQ quiz to track subjects.</p>';
            return;
        }
        container.innerHTML = subjects
            .map(function (subj) {
                var pct = Number(subj.progress_percent || 0);
                var details = subj.quizzes_taken > 0
                    ? "Avg MCQ: " + subj.avg_quiz_score + "% (" + subj.quizzes_taken + " test" + (subj.quizzes_taken > 1 ? "s" : "") + ")"
                    : subj.summary_count + " summary &bull; " + subj.question_count + " Q&A";
                return (
                    '<div class="subject-progress-row">' +
                    '<div class="subject-progress-head">' +
                    "<strong>" + utils.escapeHtml(subj.subject_name) + "</strong>" +
                    '<span class="muted">' + details + "</span>" +
                    "</div>" +
                    '<div class="progress-track">' +
                    '<div class="progress-fill" style="width: ' + pct + '%;"></div>' +
                    "</div>" +
                    "</div>"
                );
            })
            .join("");
    }

    function updateCircularProgress(percent) {
        var circle = document.getElementById("overviewProgressCircle");
        var label = document.getElementById("overviewCircularPercent");
        var pct = Math.max(0, Math.min(Number(percent || 0), 100));
        var circumference = 2 * Math.PI * 50; // 314.159
        var offset = circumference - (pct / 100) * circumference;
        if (circle) {
            circle.setAttribute("stroke-dasharray", circumference.toFixed(2));
            circle.setAttribute("stroke-dashoffset", offset.toFixed(2));
        }
        if (label) {
            label.textContent = pct + "%";
        }
    }

    async function loadDashboardOverview() {
        try {
            var data = await utils.apiFetch("/api/dashboard/overview");
            var stats = data.stats || {};

            var totalPdfs = stats.total_pdfs || 0;
            var totalMaterials = stats.total_materials || 0;
            var totalSummaries = stats.total_summaries || 0;
            var totalTwoMark = stats.total_two_mark_questions || 0;
            var totalMcqs = stats.total_mcq_tests || 0;

            document.getElementById("statTotalPdfs").textContent = totalPdfs;
            document.getElementById("statTotalSummaries").textContent = totalSummaries;
            document.getElementById("statTotalTwoMark").textContent = totalTwoMark;
            document.getElementById("statTotalMcqTests").textContent = totalMcqs;

            var matNote = document.getElementById("statMaterialsNote");
            if (matNote) {
                var pastedCount = Math.max(totalMaterials - totalPdfs, 0);
                matNote.textContent = pastedCount > 0
                    ? totalPdfs + " PDF(s) + " + pastedCount + " saved note(s)"
                    : "Uploaded PDF documents";
            }

            var avgNote = document.getElementById("statQuizAvgNote");
            if (avgNote) {
                avgNote.textContent = totalMcqs > 0
                    ? "Avg score: " + (stats.average_quiz_score || 0) + "%"
                    : "Completed quizzes";
            }

            // Subtle proportional bars on the 4 KPI cards
            document.getElementById("statLinePdfs").style.width = Math.min(100, totalPdfs * 20) + "%";
            document.getElementById("statLineSummaries").style.width = Math.min(100, totalSummaries * 20) + "%";
            document.getElementById("statLineTwoMark").style.width = Math.min(100, totalTwoMark * 8) + "%";
            document.getElementById("statLineMcq").style.width = (totalMcqs > 0 ? Math.max(15, stats.average_quiz_score || 0) : 0) + "%";

            updateCircularProgress(stats.progress_percent || 0);
            renderSubjectProgressBars(document.getElementById("overviewSubjectsList"), data.subjects || []);
            renderActivitiesList(document.getElementById("overviewActivitiesList"), data.recent_activities || []);
        } catch (err) {
            utils.showToast("Failed to load dashboard overview: " + err.message, "error");
        }
    }

    // =========================================================================
    // Module 2: PDF Upload, Pasted Notes & AI Notes Summarizer
    // =========================================================================

    function populateMaterialSelectors(materials) {
        document.querySelectorAll(".material-selector").forEach(function (selectEl) {
            var currentVal = selectEl.value;
            var defaultLabel = selectEl.options.length > 0 ? selectEl.options[0].textContent : "-- Select Saved Material --";
            selectEl.innerHTML = '<option value="">' + utils.escapeHtml(defaultLabel) + "</option>";
            materials.forEach(function (m) {
                var opt = document.createElement("option");
                opt.value = String(m.id);
                opt.textContent = "[" + m.subject_name + "] " + m.original_filename + " (" + m.page_count + "p)";
                selectEl.appendChild(opt);
            });
            if (currentVal) selectEl.value = currentVal;
        });
    }

    function showExtractedMaterial(material) {
        var card = document.getElementById("extractedViewerCard");
        if (!card || !material) return;
        state.lastExtractedText = material.extracted_text || "";
        if (material.id) {
            state.materialTextCache[String(material.id)] = material;
        }
        document.getElementById("extractedViewerTitle").textContent = material.original_filename;
        document.getElementById("extractedViewerMeta").textContent =
            material.subject_name + " • " + material.page_count + " page(s) • " + state.lastExtractedText.length + " chars";
        document.getElementById("extractedTextDisplay").textContent = state.lastExtractedText;
        card.classList.remove("hidden");

        card.dataset.activeDocId = String(material.id || "");
        card.dataset.activeSubject = material.subject_name || "General";
    }

    function initMaterialSelectorsSync() {
        var selectorMappings = [
            { selectId: "summaryDocSelect", subjectId: "summarySubjectInput", textId: "summarySourceText" },
            { selectId: "twoMarkDocSelect", subjectId: "twoMarkSubjectInput", textId: "twoMarkSourceText" },
            { selectId: "mcqDocSelect", subjectId: "mcqSubjectInput", textId: "mcqSourceText" },
        ];

        selectorMappings.forEach(function (cfg) {
            var selectEl = document.getElementById(cfg.selectId);
            if (!selectEl) return;
            selectEl.addEventListener("change", async function () {
                var docId = selectEl.value;
                if (!docId) return;
                try {
                    var mat = state.materialTextCache[docId];
                    if (!mat) {
                        var res = await utils.apiFetch("/api/materials/" + docId);
                        mat = res.material;
                        state.materialTextCache[docId] = mat;
                    }
                    if (mat) {
                        var subjEl = cfg.subjectId ? document.getElementById(cfg.subjectId) : null;
                        if (subjEl && mat.subject_name) subjEl.value = mat.subject_name;
                        var textEl = cfg.textId ? document.getElementById(cfg.textId) : null;
                        if (textEl && mat.extracted_text) textEl.value = mat.extracted_text;
                    }
                } catch (err) {
                    utils.showToast("Could not load selected material: " + err.message, "error");
                }
            });
        });
    }

    async function loadMaterials() {
        try {
            var data = await utils.apiFetch("/api/materials");
            state.materials = data.materials || [];
            populateMaterialSelectors(state.materials);

            var listEl = document.getElementById("materialsList");
            if (!listEl) return;
            if (state.materials.length === 0) {
                listEl.innerHTML = '<p class="empty-state">No PDFs or notes saved yet.</p>';
                return;
            }
            listEl.innerHTML = state.materials
                .map(function (m) {
                    var typeBadge = m.source_type === "pdf" ? "PDF" : "Notes";
                    return (
                        '<div class="item-row" data-doc-id="' + m.id + '">' +
                        '<div class="item-main">' +
                        '<div class="inline-badges">' +
                        '<span class="tag-pill">' + typeBadge + "</span>" +
                        "<strong>" + utils.escapeHtml(m.original_filename) + "</strong>" +
                        '<span class="muted">(' + utils.escapeHtml(m.subject_name) + ")</span>" +
                        "</div>" +
                        '<p class="muted snippet">' + utils.escapeHtml(m.preview_text || "") + "...</p>" +
                        "</div>" +
                        '<div class="btn-group">' +
                        '<button type="button" class="btn btn-outline btn-sm view-material-btn" data-id="' + m.id + '">View Text</button>' +
                        '<button type="button" class="btn btn-danger-outline btn-sm delete-material-btn" data-id="' + m.id + '">Delete</button>' +
                        "</div>" +
                        "</div>"
                    );
                })
                .join("");

            listEl.querySelectorAll(".view-material-btn").forEach(function (btn) {
                btn.addEventListener("click", async function () {
                    try {
                        var res = await utils.apiFetch("/api/materials/" + btn.getAttribute("data-id"));
                        showExtractedMaterial(res.material);
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });

            listEl.querySelectorAll(".delete-material-btn").forEach(function (btn) {
                btn.addEventListener("click", async function () {
                    var delId = btn.getAttribute("data-id");
                    try {
                        await utils.apiFetch("/api/materials/" + delId, { method: "DELETE" });
                        delete state.materialTextCache[String(delId)];
                        var viewerCard = document.getElementById("extractedViewerCard");
                        if (viewerCard && viewerCard.dataset.activeDocId === String(delId)) {
                            viewerCard.classList.add("hidden");
                            viewerCard.dataset.activeDocId = "";
                            state.lastExtractedText = "";
                        }
                        utils.showToast("Material deleted.", "info");
                        loadMaterials();
                        loadDashboardOverview();
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });
        } catch (err) {
            utils.showToast("Unable to load materials: " + err.message, "error");
        }
    }

    function displaySummaryNote(note, notice, allowRegenerate) {
        state.latestSummary = note;
        var card = document.getElementById("summaryOutputCard");
        card.classList.remove("hidden");
        document.getElementById("summaryResultTitle").textContent = note.title;
        var noticeEl = document.getElementById("summaryNotice");
        if (noticeEl) {
            noticeEl.textContent = notice || (note.subject_name ? "Subject: " + note.subject_name : "");
        }

        var conceptsEl = document.getElementById("summaryKeyConcepts");
        conceptsEl.innerHTML = (note.key_concepts || [])
            .map(function (c) {
                return '<span class="concept-chip">' + utils.escapeHtml(c) + "</span>";
            })
            .join("");

        document.getElementById("summaryMarkdownOutput").innerHTML = utils.renderMarkdownSimple(note.summary_markdown);
        var regenBtn = document.getElementById("regenerateSummaryBtn");
        if (regenBtn) {
            var hasSource =
                Boolean(document.getElementById("summarySourceText").value.trim()) ||
                Boolean(document.getElementById("summaryDocSelect").value);
            regenBtn.disabled = !(allowRegenerate && hasSource);
        }
    }

    async function loadSavedNotes() {
        try {
            var data = await utils.apiFetch("/api/notes");
            state.notes = data.notes || [];
            var listEl = document.getElementById("savedNotesList");
            if (!listEl) return;
            if (state.notes.length === 0) {
                listEl.innerHTML = '<p class="empty-state">No summaries generated yet.</p>';
                return;
            }
            listEl.innerHTML = state.notes
                .map(function (n) {
                    return (
                        '<div class="item-row">' +
                        '<div class="item-main">' +
                        '<div class="inline-badges">' +
                        '<span class="tag-pill">' + utils.escapeHtml(n.subject_name) + "</span>" +
                        "<strong>" + utils.escapeHtml(n.title) + "</strong>" +
                        "</div>" +
                        '<small class="muted">Concepts: ' + utils.escapeHtml((n.key_concepts || []).join(", ")) + "</small>" +
                        "</div>" +
                        '<div class="btn-group">' +
                        '<button type="button" class="btn btn-outline btn-sm view-note-btn" data-id="' + n.id + '">Open</button>' +
                        '<button type="button" class="btn btn-danger-outline btn-sm delete-note-btn" data-id="' + n.id + '">Delete</button>' +
                        "</div>" +
                        "</div>"
                    );
                })
                .join("");

            listEl.querySelectorAll(".view-note-btn").forEach(function (btn) {
                btn.addEventListener("click", function () {
                    var id = Number(btn.getAttribute("data-id"));
                    var found = state.notes.find(function (item) { return item.id === id; });
                    if (found) displaySummaryNote(found, "", false);
                });
            });

            listEl.querySelectorAll(".delete-note-btn").forEach(function (btn) {
                btn.addEventListener("click", async function () {
                    try {
                        await utils.apiFetch("/api/notes/" + btn.getAttribute("data-id"), { method: "DELETE" });
                        utils.showToast("Summary deleted.", "info");
                        loadSavedNotes();
                        loadDashboardOverview();
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });
        } catch (err) {
            utils.showToast("Failed to load summaries: " + err.message, "error");
        }
    }

    async function runSummarize() {
        setAlert("summarizerError", "");
        var btn = document.getElementById("summarizeBtn");
        var payload = {
            document_id: document.getElementById("summaryDocSelect").value || null,
            subject_name: document.getElementById("summarySubjectInput").value.trim(),
            title: document.getElementById("summaryTitleInput").value.trim(),
            source_text: document.getElementById("summarySourceText").value.trim(),
        };

        utils.setButtonLoading(btn, true, "Generating...");
        try {
            var data = await utils.apiFetch("/api/notes/summarize", {
                method: "POST",
                body: JSON.stringify(payload),
            });
            displaySummaryNote(data.note, data.notice, true);
            utils.showToast("Summary generated!", "success");
            await loadSavedNotes();
            await loadDashboardOverview();
        } catch (err) {
            setAlert("summarizerError", err.message, "error");
        } finally {
            utils.setButtonLoading(btn, false);
        }
    }

    function initPdfAndSummarizerModule() {
        initMaterialSelectorsSync();

        var dropZone = document.getElementById("pdfDropZone");
        var fileInput = document.getElementById("pdfFileInput");
        if (dropZone && fileInput) {
            ["dragenter", "dragover"].forEach(function (evtName) {
                dropZone.addEventListener(evtName, function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    dropZone.classList.add("dragover");
                });
            });
            ["dragleave", "drop"].forEach(function (evtName) {
                dropZone.addEventListener(evtName, function (e) {
                    e.preventDefault();
                    e.stopPropagation();
                    dropZone.classList.remove("dragover");
                });
            });
            dropZone.addEventListener("drop", function (e) {
                if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
                    try {
                        var dt = new DataTransfer();
                        dt.items.add(e.dataTransfer.files[0]);
                        fileInput.files = dt.files;
                    } catch (err) {}
                }
            });
        }

        var pdfForm = document.getElementById("pdfUploadForm");
        if (pdfForm) {
            pdfForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("pdfUploadError", "");
                var fileEl = document.getElementById("pdfFileInput");
                var subjectEl = document.getElementById("pdfSubjectInput");
                var btn = document.getElementById("pdfUploadBtn");

                if (!fileEl.files || !fileEl.files[0]) {
                    setAlert("pdfUploadError", "Please choose a PDF file to upload.");
                    return;
                }
                var chosenFile = fileEl.files[0];
                if (chosenFile.size > state.maxUploadMb * 1024 * 1024) {
                    setAlert("pdfUploadError", "File exceeds the maximum allowed size of " + state.maxUploadMb + " MB.");
                    return;
                }

                var formData = new FormData();
                formData.append("file", chosenFile);
                formData.append("subject_name", subjectEl.value.trim() || "General");

                utils.setButtonLoading(btn, true, "Extracting PDF...");
                try {
                    var data = await utils.apiFetch("/api/materials/upload-pdf", {
                        method: "POST",
                        body: formData,
                    });
                    utils.showToast("PDF extracted successfully!", "success");
                    showExtractedMaterial(data.material);
                    // Pre-fill summarizer fields for convenience
                    document.getElementById("summarySubjectInput").value = data.material.subject_name || "";
                    document.getElementById("summarySourceText").value = data.material.extracted_text || "";
                    pdfForm.reset();
                    await loadMaterials();
                    if (data.material && data.material.id) {
                        document.getElementById("summaryDocSelect").value = String(data.material.id);
                    }
                    await loadDashboardOverview();
                } catch (err) {
                    setAlert("pdfUploadError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var pasteForm = document.getElementById("pasteNotesForm");
        if (pasteForm) {
            pasteForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("pasteNotesError", "");
                var btn = document.getElementById("pasteNotesBtn");
                var payload = {
                    subject_name: document.getElementById("pasteSubjectInput").value.trim() || "General",
                    title: document.getElementById("pasteTitleInput").value.trim() || "Lecture Notes",
                    content: document.getElementById("pasteContentInput").value.trim(),
                };

                utils.setButtonLoading(btn, true, "Saving Notes...");
                try {
                    var data = await utils.apiFetch("/api/materials/paste-notes", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    utils.showToast("Lecture notes saved!", "success");
                    showExtractedMaterial(data.material);
                    document.getElementById("summarySubjectInput").value = data.material.subject_name || "";
                    document.getElementById("summarySourceText").value = data.material.extracted_text || "";
                    pasteForm.reset();
                    await loadMaterials();
                    if (data.material && data.material.id) {
                        document.getElementById("summaryDocSelect").value = String(data.material.id);
                    }
                    await loadDashboardOverview();
                } catch (err) {
                    setAlert("pasteNotesError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var pasteDirectBtn = document.getElementById("pasteUseDirectBtn");
        if (pasteDirectBtn) {
            pasteDirectBtn.addEventListener("click", function () {
                var subj = document.getElementById("pasteSubjectInput").value.trim();
                var title = document.getElementById("pasteTitleInput").value.trim();
                var content = document.getElementById("pasteContentInput").value.trim();
                if (!content) {
                    setAlert("pasteNotesError", "Please paste some notes first.");
                    return;
                }
                setAlert("pasteNotesError", "");
                if (subj) document.getElementById("summarySubjectInput").value = subj;
                if (title) document.getElementById("summaryTitleInput").value = title;
                document.getElementById("summarySourceText").value = content;
                document.getElementById("summaryDocSelect").value = "";
                document.getElementById("summarySourceText").focus();
            });
        }

        function transferExtracted(targetSection, docSelectId, subjectInputId, textAreaId) {
            var card = document.getElementById("extractedViewerCard");
            var docId = card ? card.dataset.activeDocId : "";
            var subj = card ? card.dataset.activeSubject : "";
            if (docSelectId && docId) document.getElementById(docSelectId).value = docId;
            if (subjectInputId && subj) document.getElementById(subjectInputId).value = subj;
            if (textAreaId && state.lastExtractedText) document.getElementById(textAreaId).value = state.lastExtractedText;
            if (targetSection !== "summarizer") {
                switchSection(targetSection);
            } else {
                document.getElementById("summarySourceText").focus();
            }
        }

        var sBtn = document.getElementById("sendExtractedToSummaryBtn");
        if (sBtn) sBtn.addEventListener("click", function () {
            transferExtracted("summarizer", "summaryDocSelect", "summarySubjectInput", "summarySourceText");
        });
        var tBtn = document.getElementById("sendExtractedToTwoMarkBtn");
        if (tBtn) tBtn.addEventListener("click", function () {
            transferExtracted("twomark", "twoMarkDocSelect", "twoMarkSubjectInput", "twoMarkSourceText");
        });
        var mBtn = document.getElementById("sendExtractedToMcqBtn");
        if (mBtn) mBtn.addEventListener("click", function () {
            transferExtracted("mcq", "mcqDocSelect", "mcqSubjectInput", "mcqSourceText");
        });
        var copyExtBtn = document.getElementById("copyExtractedBtn");
        if (copyExtBtn) copyExtBtn.addEventListener("click", function () {
            utils.copyText(state.lastExtractedText, copyExtBtn);
        });

        var sumForm = document.getElementById("summarizerForm");
        if (sumForm) {
            sumForm.addEventListener("submit", function (e) {
                e.preventDefault();
                runSummarize();
            });
        }
        var regenSumBtn = document.getElementById("regenerateSummaryBtn");
        if (regenSumBtn) regenSumBtn.addEventListener("click", runSummarize);

        var clearSumBtn = document.getElementById("clearSummaryBtn");
        if (clearSumBtn) {
            clearSumBtn.addEventListener("click", function () {
                document.getElementById("summaryDocSelect").value = "";
                document.getElementById("summarySubjectInput").value = "";
                document.getElementById("summaryTitleInput").value = "";
                document.getElementById("summarySourceText").value = "";
                setAlert("summarizerError", "");
                document.getElementById("summaryOutputCard").classList.add("hidden");
                document.getElementById("regenerateSummaryBtn").disabled = true;
                state.latestSummary = null;
            });
        }

        var copySumBtn = document.getElementById("copySummaryBtn");
        if (copySumBtn) copySumBtn.addEventListener("click", function () {
            if (!state.latestSummary) return;
            utils.copyText(state.latestSummary.title + "\n\n" + state.latestSummary.summary_markdown, copySumBtn);
        });

        var dlSumBtn = document.getElementById("downloadSummaryBtn");
        if (dlSumBtn) dlSumBtn.addEventListener("click", function () {
            if (!state.latestSummary) return;
            var safeTitle = (state.latestSummary.title || "study_summary").toLowerCase().replace(/[^a-z0-9]+/g, "_");
            utils.downloadTextFile(safeTitle + ".md", "# " + state.latestSummary.title + "\n\n" + state.latestSummary.summary_markdown);
        });
    }

    // =========================================================================
    // Module 3: 2-Mark Question Generator
    // =========================================================================

    function formatTwoMarkText(questions) {
        return questions
            .map(function (q, idx) {
                return (
                    "Q" + (idx + 1) + ". [" + q.subject_name + " - " + q.unit_name + "] (2 Marks)\n" +
                    "Question: " + q.question_text + "\n" +
                    "Answer: " + q.answer_text
                );
            })
            .join("\n\n");
    }

    function displayTwoMarkSet(data) {
        state.latestTwoMark = data.questions || [];
        var card = document.getElementById("twoMarkOutputCard");
        card.classList.remove("hidden");
        document.getElementById("twoMarkNotice").textContent =
            data.notice || ("Subject: " + (data.subject_name || "General") + " • " + (data.unit_name || "Unit 1"));

        var list = document.getElementById("twoMarkResultsList");
        list.innerHTML = state.latestTwoMark
            .map(function (q, i) {
                return (
                    '<article class="qa-card">' +
                    '<div class="qa-meta">' +
                    '<span class="tag-pill">' + utils.escapeHtml(q.subject_name) + " &bull; " + utils.escapeHtml(q.unit_name) + "</span>" +
                    '<span class="marks-pill">2 Marks</span>' +
                    "</div>" +
                    "<h4>Q" + (i + 1) + ". " + utils.escapeHtml(q.question_text) + "</h4>" +
                    '<p class="qa-answer"><strong>Answer:</strong> ' + utils.escapeHtml(q.answer_text) + "</p>" +
                    "</article>"
                );
            })
            .join("");

        document.getElementById("regenerateTwoMarkBtn").disabled = false;
    }

    async function loadSavedTwoMark() {
        try {
            var data = await utils.apiFetch("/api/two-mark");
            state.twoMarkQuestions = data.questions || [];
            var container = document.getElementById("savedTwoMarkList");
            if (!container) return;

            if (state.twoMarkQuestions.length === 0) {
                container.innerHTML = '<p class="empty-state">No 2-mark questions saved yet.</p>';
                return;
            }

            var grouped = {};
            state.twoMarkQuestions.forEach(function (q) {
                var subj = q.subject_name || "General";
                var unit = q.unit_name || "Unit 1";
                if (!grouped[subj]) grouped[subj] = {};
                if (!grouped[subj][unit]) grouped[subj][unit] = [];
                grouped[subj][unit].push(q);
            });

            var html = [];
            Object.keys(grouped).forEach(function (subj) {
                html.push('<div class="subject-group">');
                html.push('<h4 class="group-heading">' + utils.escapeHtml(subj) + "</h4>");
                Object.keys(grouped[subj]).forEach(function (unit) {
                    html.push('<div class="unit-group"><h5>' + utils.escapeHtml(unit) + "</h5>");
                    grouped[subj][unit].forEach(function (q) {
                        html.push(
                            '<div class="qa-card">' +
                            '<div class="qa-top-row">' +
                            "<strong>" + utils.escapeHtml(q.question_text) + "</strong>" +
                            '<button type="button" class="btn btn-danger-outline btn-xs delete-2m-btn" data-id="' + q.id + '">Delete</button>' +
                            "</div>" +
                            "<p class=\"qa-answer\">" + utils.escapeHtml(q.answer_text) + "</p>" +
                            "</div>"
                        );
                    });
                    html.push("</div>");
                });
                html.push("</div>");
            });
            container.innerHTML = html.join("");

            container.querySelectorAll(".delete-2m-btn").forEach(function (btn) {
                btn.addEventListener("click", async function () {
                    try {
                        await utils.apiFetch("/api/two-mark/" + btn.getAttribute("data-id"), { method: "DELETE" });
                        await loadSavedTwoMark();
                        await loadDashboardOverview();
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });
        } catch (err) {
            utils.showToast("Failed to load 2-mark questions: " + err.message, "error");
        }
    }

    async function runGenerateTwoMark() {
        setAlert("twoMarkError", "");
        var btn = document.getElementById("generateTwoMarkBtn");
        var payload = {
            document_id: document.getElementById("twoMarkDocSelect").value || null,
            subject_name: document.getElementById("twoMarkSubjectInput").value.trim(),
            unit_name: document.getElementById("twoMarkUnitInput").value.trim() || "Unit 1",
            count: Number(document.getElementById("twoMarkCountInput").value || 6),
            source_text: document.getElementById("twoMarkSourceText").value.trim(),
        };

        utils.setButtonLoading(btn, true, "Generating...");
        try {
            var data = await utils.apiFetch("/api/two-mark/generate", {
                method: "POST",
                body: JSON.stringify(payload),
            });
            displayTwoMarkSet(data);
            utils.showToast("2-mark questions generated!", "success");
            await loadSavedTwoMark();
            await loadDashboardOverview();
        } catch (err) {
            setAlert("twoMarkError", err.message);
        } finally {
            utils.setButtonLoading(btn, false);
        }
    }

    function initTwoMarkModule() {
        var form = document.getElementById("twoMarkForm");
        if (form) {
            form.addEventListener("submit", function (e) {
                e.preventDefault();
                runGenerateTwoMark();
            });
        }
        var regen = document.getElementById("regenerateTwoMarkBtn");
        if (regen) regen.addEventListener("click", runGenerateTwoMark);

        var clearBtn = document.getElementById("clearTwoMarkBtn");
        if (clearBtn) {
            clearBtn.addEventListener("click", function () {
                document.getElementById("twoMarkDocSelect").value = "";
                document.getElementById("twoMarkSubjectInput").value = "";
                document.getElementById("twoMarkUnitInput").value = "Unit 1";
                document.getElementById("twoMarkSourceText").value = "";
                setAlert("twoMarkError", "");
                document.getElementById("twoMarkOutputCard").classList.add("hidden");
                document.getElementById("regenerateTwoMarkBtn").disabled = true;
                state.latestTwoMark = null;
            });
        }

        var copyBtn = document.getElementById("copyTwoMarkBtn");
        if (copyBtn) copyBtn.addEventListener("click", function () {
            if (state.latestTwoMark) utils.copyText(formatTwoMarkText(state.latestTwoMark), copyBtn);
        });

        var dlBtn = document.getElementById("downloadTwoMarkBtn");
        if (dlBtn) dlBtn.addEventListener("click", function () {
            if (state.latestTwoMark) utils.downloadTextFile("two_mark_questions.txt", formatTwoMarkText(state.latestTwoMark));
        });
    }

    // =========================================================================
    // Module 4: Randomized MCQ Generator & Step-by-Step Quiz Runner
    // =========================================================================

    function renderQuizStep() {
        var quiz = state.activeQuiz;
        if (!quiz || !quiz.questions || quiz.questions.length === 0) return;

        var total = quiz.questions.length;
        var idx = Math.max(0, Math.min(quiz.currentIndex, total - 1));
        quiz.currentIndex = idx;
        var q = quiz.questions[idx];
        var qid = String(q.id);
        var selectedVal = quiz.answers[qid] || "";

        document.getElementById("quizQuestionCounter").textContent = "Question " + (idx + 1) + " of " + total;
        var pct = Math.round(((idx + 1) / total) * 100);
        document.getElementById("quizProgressBar").style.width = pct + "%";

        // Step indicator dots
        var dotsEl = document.getElementById("quizStepDots");
        dotsEl.innerHTML = quiz.questions
            .map(function (item, stepIdx) {
                var cls = "quiz-step-dot";
                if (stepIdx === idx) cls += " current";
                else if (quiz.answers[String(item.id)]) cls += " answered";
                return '<button type="button" class="' + cls + '" data-step="' + stepIdx + '">' + (stepIdx + 1) + "</button>";
            })
            .join("");

        dotsEl.querySelectorAll(".quiz-step-dot").forEach(function (dotBtn) {
            dotBtn.addEventListener("click", function () {
                quiz.currentIndex = Number(dotBtn.getAttribute("data-step"));
                renderQuizStep();
            });
        });

        // Question card with 4 selectable options
        var topicTag = q.topic_label ? '<span class="tag-pill">' + utils.escapeHtml(q.topic_label) + "</span>" : "";
        var optionsHtml = (q.options || [])
            .map(function (opt, optIdx) {
                var inputId = "mcq_" + qid + "_" + optIdx;
                var isChecked = selectedVal === opt;
                return (
                    '<label class="mcq-option' + (isChecked ? " selected" : "") + '" for="' + inputId + '">' +
                    '<input type="radio" id="' + inputId + '" name="active_mcq_option" value="' + utils.escapeHtml(opt) + '"' + (isChecked ? " checked" : "") + ">" +
                    "<span>" + utils.escapeHtml(opt) + "</span>" +
                    "</label>"
                );
            })
            .join("");

        var box = document.getElementById("quizActiveQuestionBox");
        box.innerHTML =
            '<div class="qa-meta">' + topicTag + '<span class="marks-pill">1 Mark</span></div>' +
            "<h4>Q" + (idx + 1) + ". " + utils.escapeHtml(q.question) + "</h4>" +
            '<div class="mcq-options-grid">' + optionsHtml + "</div>";

        box.querySelectorAll('input[name="active_mcq_option"]').forEach(function (radio) {
            radio.addEventListener("change", function () {
                quiz.answers[qid] = radio.value;
                renderQuizStep();
            });
        });

        document.getElementById("quizPrevBtn").disabled = idx === 0;
        document.getElementById("quizNextBtn").disabled = idx >= total - 1;
    }

    function startActiveQuiz(quizData) {
        state.activeQuiz = {
            quiz_session_id: quizData.quiz_session_id,
            subject_name: quizData.subject_name,
            questions: quizData.questions || [],
            answers: {},
            currentIndex: 0,
        };
        document.getElementById("quizResultsCard").classList.add("hidden");
        document.getElementById("activeQuizCard").classList.remove("hidden");

        document.getElementById("activeQuizHeading").textContent = quizData.subject_name + " — Practice Quiz";
        document.getElementById("mcqNotice").textContent =
            quizData.notice || "Questions and answer options are randomized for this attempt.";

        renderQuizStep();
    }

    function renderQuizResults(result) {
        document.getElementById("activeQuizCard").classList.add("hidden");
        var resCard = document.getElementById("quizResultsCard");
        resCard.classList.remove("hidden");

        document.getElementById("quizResultTitle").textContent = result.subject_name + " — Quiz Result";
        document.getElementById("quizScoreHeadline").textContent =
            "Scored " + result.correct_count + " out of " + result.total_questions + " (" + result.score_percent + "%)";

        document.getElementById("resTotalQ").textContent = result.total_questions;
        document.getElementById("resCorrectQ").textContent = result.correct_count;
        document.getElementById("resIncorrectQ").textContent = result.incorrect_count;
        document.getElementById("resUnansweredQ").textContent = result.unanswered_count;
        document.getElementById("resScoreFraction").textContent = result.correct_count + "/" + result.total_questions;
        document.getElementById("resPercent").textContent = result.score_percent + "%";

        var reviewEl = document.getElementById("quizReviewContainer");
        reviewEl.innerHTML = (result.review || [])
            .map(function (item, idx) {
                var status = item.status || (item.is_correct ? "correct" : (item.selected_answer ? "incorrect" : "unanswered"));
                var cardCls = status === "correct" ? "review-correct" : (status === "unanswered" ? "review-unanswered" : "review-wrong");
                var statusLabel = status === "correct" ? "Correct" : (status === "unanswered" ? "Unanswered" : "Incorrect");
                var selectedDisplay = item.selected_answer ? utils.escapeHtml(item.selected_answer) : "<em>Not answered</em>";

                return (
                    '<div class="quiz-question-card ' + cardCls + '">' +
                    '<div class="qa-top-row">' +
                    "<h4>Q" + (idx + 1) + ". " + utils.escapeHtml(item.question) + "</h4>" +
                    '<span class="tag-pill">' + statusLabel + "</span>" +
                    "</div>" +
                    "<p><strong>Your Answer:</strong> " + selectedDisplay + "</p>" +
                    "<p><strong>Correct Answer:</strong> " + utils.escapeHtml(item.correct_answer) + "</p>" +
                    '<p class="muted"><strong>Explanation:</strong> ' + utils.escapeHtml(item.explanation) + "</p>" +
                    "</div>"
                );
            })
            .join("");
    }

    async function loadQuizHistory() {
        try {
            var data = await utils.apiFetch("/api/mcq/history");
            var listEl = document.getElementById("quizHistoryList");
            if (!listEl) return;
            var results = data.results || [];
            if (results.length === 0) {
                listEl.innerHTML = '<p class="empty-state">No practice quizzes completed yet.</p>';
                return;
            }
            listEl.innerHTML = results
                .map(function (r) {
                    return (
                        '<div class="item-row">' +
                        '<div class="item-main">' +
                        "<strong>" + utils.escapeHtml(r.subject_name) + " Quiz</strong>" +
                        '<small class="muted"> &bull; ' + utils.escapeHtml(r.completed_at) + "</small>" +
                        "</div>" +
                        '<div class="btn-group">' +
                        '<span class="marks-pill">' + r.correct_count + "/" + r.total_questions + " (" + r.score_percent + "%)</span>" +
                        '<button type="button" class="btn btn-outline btn-xs view-quiz-detail-btn" data-id="' + r.id + '">Review</button>' +
                        "</div>" +
                        "</div>"
                    );
                })
                .join("");

            listEl.querySelectorAll(".view-quiz-detail-btn").forEach(function (btn) {
                btn.addEventListener("click", async function () {
                    try {
                        var detail = await utils.apiFetch("/api/mcq/results/" + btn.getAttribute("data-id"));
                        switchSection("mcq");
                        renderQuizResults(detail.result);
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });
        } catch (err) {
            utils.showToast("Failed to load quiz history: " + err.message, "error");
        }
    }

    function initMcqModule() {
        var genForm = document.getElementById("mcqGenerateForm");
        if (genForm) {
            genForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("mcqError", "");
                var btn = document.getElementById("generateMcqBtn");
                var payload = {
                    document_id: document.getElementById("mcqDocSelect").value || null,
                    subject_name: document.getElementById("mcqSubjectInput").value.trim(),
                    count: Number(document.getElementById("mcqCountInput").value || 5),
                    source_text: document.getElementById("mcqSourceText").value.trim(),
                };

                utils.setButtonLoading(btn, true, "Building Quiz...");
                try {
                    var data = await utils.apiFetch("/api/mcq/generate", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    startActiveQuiz(data);
                    utils.showToast("Randomized MCQ quiz ready!", "success");
                } catch (err) {
                    setAlert("mcqError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var clearMcqBtn = document.getElementById("clearMcqBtn");
        if (clearMcqBtn) {
            clearMcqBtn.addEventListener("click", function () {
                document.getElementById("mcqDocSelect").value = "";
                document.getElementById("mcqSubjectInput").value = "";
                document.getElementById("mcqSourceText").value = "";
                setAlert("mcqError", "");
                document.getElementById("activeQuizCard").classList.add("hidden");
                document.getElementById("quizResultsCard").classList.add("hidden");
                state.activeQuiz = null;
            });
        }

        document.getElementById("quizPrevBtn").addEventListener("click", function () {
            if (!state.activeQuiz) return;
            state.activeQuiz.currentIndex = Math.max(0, state.activeQuiz.currentIndex - 1);
            renderQuizStep();
        });

        document.getElementById("quizNextBtn").addEventListener("click", function () {
            if (!state.activeQuiz) return;
            state.activeQuiz.currentIndex = Math.min(state.activeQuiz.questions.length - 1, state.activeQuiz.currentIndex + 1);
            renderQuizStep();
        });

        document.getElementById("submitQuizBtn").addEventListener("click", async function () {
            if (!state.activeQuiz) return;
            var btn = document.getElementById("submitQuizBtn");
            utils.setButtonLoading(btn, true, "Submitting...");
            try {
                var data = await utils.apiFetch("/api/mcq/submit", {
                    method: "POST",
                    body: JSON.stringify({
                        quiz_session_id: state.activeQuiz.quiz_session_id,
                        answers: state.activeQuiz.answers,
                    }),
                });
                state.activeQuiz = null;
                renderQuizResults(data.result);
                utils.showToast("Quiz scored and saved!", "success");
                await loadQuizHistory();
                await loadDashboardOverview();
            } catch (err) {
                setAlert("mcqError", err.message);
            } finally {
                utils.setButtonLoading(btn, false);
            }
        });

        var newQuizBtn = document.getElementById("startNewQuizBtn");
        if (newQuizBtn) {
            newQuizBtn.addEventListener("click", function () {
                document.getElementById("quizResultsCard").classList.add("hidden");
                document.getElementById("mcqSourceText").focus();
            });
        }
    }

    // =========================================================================
    // Module 5: Learning Performance Overview
    // =========================================================================

    function renderScoreChart(container, trend) {
        if (!container) return;
        if (!trend || trend.length === 0) {
            container.innerHTML = '<p class="empty-state">Complete an MCQ quiz to view your score trend chart.</p>';
            return;
        }
        var bars = trend
            .map(function (pt) {
                var score = Math.max(0, Math.min(Number(pt.score_percent || 0), 100));
                var barCls = score >= 60 ? "score-bar-fill" : "score-bar-fill fill-yellow";
                return (
                    '<div class="score-bar-col">' +
                    '<span class="score-bar-val">' + score + "%</span>" +
                    '<div class="score-bar-track"><div class="' + barCls + '" style="height: ' + Math.max(score, 6) + '%;"></div></div>' +
                    '<span class="score-bar-label" title="' + utils.escapeHtml(pt.completed_at) + '">' + utils.escapeHtml(pt.label) + "</span>" +
                    "</div>"
                );
            })
            .join("");

        container.innerHTML = '<div class="score-bars-chart">' + bars + "</div>";
    }

    async function loadPerformanceOverview() {
        try {
            var data = await utils.apiFetch("/api/performance");
            var sum = data.summary || {};

            document.getElementById("perfQuizzesTaken").textContent = sum.completed_tests || 0;
            document.getElementById("perfAvgScore").textContent = (sum.average_score || 0) + "%";
            document.getElementById("perfBestScore").textContent = (sum.highest_score || 0) + "%";

            var totalOutputs = (sum.total_pdfs || 0) + (sum.total_summaries || 0) + (sum.total_two_mark_questions || 0);
            document.getElementById("perfStudyOutputs").textContent = totalOutputs;
            document.getElementById("perfOutputBreakdown").textContent =
                (sum.total_pdfs || 0) + " PDFs • " +
                (sum.total_summaries || 0) + " summaries • " +
                (sum.total_two_mark_questions || 0) + " 2-mark Qs";

            renderScoreChart(document.getElementById("perfScoreChart"), data.score_trend || []);
            renderSubjectProgressBars(document.getElementById("perfSubjectsList"), data.subject_progress || []);
            renderActivitiesList(document.getElementById("perfActivitiesList"), data.recent_activities || []);

            var quizBox = document.getElementById("perfQuizHistoryList");
            var history = data.quiz_history || [];
            if (history.length === 0) {
                quizBox.innerHTML = '<p class="empty-state">No MCQ tests completed yet.</p>';
            } else {
                quizBox.innerHTML = history
                    .map(function (q) {
                        return (
                            '<div class="item-row">' +
                            '<div class="item-main">' +
                            "<strong>" + utils.escapeHtml(q.subject_name) + "</strong>" +
                            '<small class="muted"> &bull; ' + utils.escapeHtml(q.completed_at) + "</small>" +
                            "</div>" +
                            '<div class="btn-group">' +
                            '<span class="marks-pill">' + q.correct_count + "/" + q.total_questions + " (" + q.score_percent + "%)</span>" +
                            '<button type="button" class="btn btn-outline btn-xs perf-review-btn" data-id="' + q.id + '">Review</button>' +
                            "</div>" +
                            "</div>"
                        );
                    })
                    .join("");

                quizBox.querySelectorAll(".perf-review-btn").forEach(function (btn) {
                    btn.addEventListener("click", async function () {
                        try {
                            var detail = await utils.apiFetch("/api/mcq/results/" + btn.getAttribute("data-id"));
                            switchSection("mcq");
                            renderQuizResults(detail.result);
                        } catch (err) {
                            utils.showToast(err.message, "error");
                        }
                    });
                });
            }
        } catch (err) {
            utils.showToast("Failed to load learning performance: " + err.message, "error");
        }
    }

    // =========================================================================
    // Supporting Section: User Profile & Settings
    // =========================================================================

    function initSettingsModule() {
        var profileForm = document.getElementById("profileForm");
        if (profileForm) {
            profileForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("profileAlert", "");
                var btn = document.getElementById("saveProfileBtn");
                var payload = {
                    full_name: document.getElementById("profileFullName").value.trim(),
                    preferred_subject: document.getElementById("profilePreferredSubject").value.trim(),
                    study_goal: document.getElementById("profileStudyGoal").value.trim(),
                };

                utils.setButtonLoading(btn, true, "Saving...");
                try {
                    var data = await utils.apiFetch("/api/profile", {
                        method: "PATCH",
                        body: JSON.stringify(payload),
                    });
                    updateDisplayedUsername(data.profile.full_name);
                    setAlert("profileAlert", data.message || "Profile saved.", "success");
                    utils.showToast("Profile updated!", "success");
                    loadDashboardOverview();
                } catch (err) {
                    setAlert("profileAlert", err.message, "error");
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var passwordForm = document.getElementById("passwordForm");
        if (passwordForm) {
            passwordForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("passwordAlert", "");
                var btn = document.getElementById("savePasswordBtn");
                var payload = {
                    current_password: document.getElementById("currentPassword").value,
                    new_password: document.getElementById("newPassword").value,
                    confirm_new_password: document.getElementById("confirmNewPassword").value,
                };

                utils.setButtonLoading(btn, true, "Updating...");
                try {
                    var data = await utils.apiFetch("/api/profile/password", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    passwordForm.reset();
                    setAlert("passwordAlert", data.message || "Password updated.", "success");
                    utils.showToast("Password updated!", "success");
                } catch (err) {
                    setAlert("passwordAlert", err.message, "error");
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }
    }

    // =========================================================================
    // Logout & Navigation Bootstrap
    // =========================================================================

    function initNavigationAndLogout() {
        document.querySelectorAll(".sidebar-nav .nav-item").forEach(function (btn) {
            btn.addEventListener("click", function () {
                switchSection(btn.getAttribute("data-section"));
            });
        });

        document.querySelectorAll("[data-goto-section]").forEach(function (btn) {
            btn.addEventListener("click", function () {
                switchSection(btn.getAttribute("data-goto-section"));
            });
        });

        var openBtn = document.getElementById("openSidebarBtn");
        var closeBtn = document.getElementById("closeSidebarBtn");
        var overlay = document.getElementById("sidebarOverlay");
        if (openBtn) openBtn.addEventListener("click", openMobileSidebar);
        if (closeBtn) closeBtn.addEventListener("click", closeMobileSidebar);
        if (overlay) overlay.addEventListener("click", closeMobileSidebar);

        var logoutBtn = document.getElementById("logoutBtn");
        if (logoutBtn) {
            logoutBtn.addEventListener("click", async function () {
                try {
                    var res = await utils.apiFetch("/api/auth/logout", { method: "POST" });
                    window.location.href = res.redirect || "/login?logged_out=1";
                } catch (err) {
                    utils.showToast("Logout error: " + err.message, "error");
                }
            });
        }
    }

    document.addEventListener("DOMContentLoaded", function () {
        initGreetingAndPopup();
        initNavigationAndLogout();
        initPdfAndSummarizerModule();
        initTwoMarkModule();
        initMcqModule();
        initSettingsModule();

        // Hydrate user's persisted records from SQLite
        loadDashboardOverview();
        loadMaterials();
        loadSavedNotes();
        loadSavedTwoMark();
        loadQuizHistory();
    });
})();
