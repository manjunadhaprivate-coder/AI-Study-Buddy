/* Dashboard interactivity for all 8 modules + Quick Revision Checklist */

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
        lastSampleAnswer: "",
        lastExtractedText: "",
        sampleReference: null,
        recognition: null,
        isRecording: false,
        showSamplePerformance: false,
    };

    var SECTION_META = {
        overview: ["Student Dashboard", "Study Smarter. Prepare Better. Achieve More."],
        materials: ["PDF Upload & Lecture Notes", "Extract PDF text with PyMuPDF or paste notes directly"],
        summarizer: ["AI Notes Summarizer", "Organize study content with headings, bullets, and key concepts"],
        twomark: ["2-Mark Question Generator", "B.Tech semester exam oriented short-answer questions & solutions"],
        mcq: ["Randomized MCQ Practice", "Shuffled questions & options with automated scoring"],
        checklist: ["Quick Revision Checklist", "Track syllabus & note topics unit-wise"],
        voice: ["Voice Reader & Smart Dictation", "Browser Speech Synthesis and Speech Recognition tools"],
        analyser: ["AI Answer Analyser", "Evaluate exam answers with indicative scoring & suggestions"],
        performance: ["Learning Performance Overview", "Actual student scores, progress, and recent activities"],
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
        if (sectionKey === "checklist") loadChecklist();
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

    function setAlert(elementId, message) {
        var el = document.getElementById(elementId);
        if (!el) return;
        if (!message) {
            el.classList.add("hidden");
            el.textContent = "";
        } else {
            el.textContent = message;
            el.classList.remove("hidden");
        }
    }

    function applyModeBadge(badgeEl, mode, label) {
        if (!badgeEl) return;
        var isAi = mode === "ai";
        badgeEl.className = "mode-badge " + (isAi ? "badge-ai" : "badge-demo");
        badgeEl.textContent = label || (isAi ? "LIVE AI" : "DEMO MODE");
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
    // Module 1: Dashboard Overview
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
                    " • " +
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
            container.innerHTML = '<p class="empty-state">No subjects tracked yet. Upload notes or add checklist topics.</p>';
            return;
        }
        container.innerHTML = subjects
            .map(function (subj) {
                var pct = Number(subj.progress_percent || 0);
                return (
                    '<div class="subject-progress-row">' +
                    '<div class="subject-progress-head">' +
                    "<strong>" + utils.escapeHtml(subj.subject_name) + "</strong>" +
                    '<span class="muted">' +
                    subj.completed_topics + "/" + (subj.total_topics || 0) + " topics (" + pct + "%)" +
                    "</span>" +
                    "</div>" +
                    '<div class="progress-track">' +
                    '<div class="progress-fill" style="width: ' + pct + '%;"></div>' +
                    "</div>" +
                    "</div>"
                );
            })
            .join("");
    }

    async function loadDashboardOverview() {
        try {
            var data = await utils.apiFetch("/api/dashboard/overview");
            var stats = data.stats || {};
            document.getElementById("statTotalSubjects").textContent = stats.total_subjects || 0;
            document.getElementById("statCompletedTopics").textContent = stats.completed_topics || 0;
            document.getElementById("statPendingTopics").textContent = stats.pending_topics || 0;
            var pct = Number(stats.progress_percent || 0);
            document.getElementById("statProgressPercent").textContent = pct + "%";
            document.getElementById("statProgressBar").style.width = pct + "%";

            renderSubjectProgressBars(document.getElementById("overviewSubjectsList"), data.subjects || []);
            renderActivitiesList(document.getElementById("overviewActivitiesList"), data.recent_activities || []);
        } catch (err) {
            utils.showToast("Failed to load dashboard overview: " + err.message, "error");
        }
    }

    // =========================================================================
    // Module 2: PDF Upload & Materials Library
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
            material.subject_name + " • " + material.page_count + " page(s) • " + (material.extracted_text || "").length + " chars";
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
            { selectId: "checklistDocSelect", subjectId: "checklistSubjectInput", textId: "checklistSourceText" },
            { selectId: "analyserDocSelect", subjectId: "analyserSubjectInput", textId: null },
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
                listEl.innerHTML = '<p class="empty-state">No PDFs or lecture notes saved yet.</p>';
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

    function initMaterialsModule() {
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
                var fileInput = document.getElementById("pdfFileInput");
                var subjectInput = document.getElementById("pdfSubjectInput");
                var btn = document.getElementById("pdfUploadBtn");

                if (!fileInput.files || !fileInput.files[0]) {
                    setAlert("pdfUploadError", "Please choose a PDF file to upload.");
                    return;
                }
                var chosenFile = fileInput.files[0];
                if (chosenFile.size > state.maxUploadMb * 1024 * 1024) {
                    setAlert("pdfUploadError", "File exceeds the maximum allowed size of " + state.maxUploadMb + " MB.");
                    return;
                }

                var formData = new FormData();
                formData.append("file", chosenFile);
                formData.append("subject_name", subjectInput.value.trim() || "General");

                utils.setButtonLoading(btn, true, "Extracting PDF...");
                try {
                    var data = await utils.apiFetch("/api/materials/upload-pdf", {
                        method: "POST",
                        body: formData,
                    });
                    utils.showToast("PDF extracted successfully!", "success");
                    showExtractedMaterial(data.material);
                    pdfForm.reset();
                    await loadMaterials();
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
                    pasteForm.reset();
                    await loadMaterials();
                    await loadDashboardOverview();
                } catch (err) {
                    setAlert("pasteNotesError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        function transferExtracted(targetSection, docSelectId, subjectInputId, textAreaId) {
            var card = document.getElementById("extractedViewerCard");
            var docId = card ? card.dataset.activeDocId : "";
            var subj = card ? card.dataset.activeSubject : "";
            if (docSelectId && docId) document.getElementById(docSelectId).value = docId;
            if (subjectInputId && subj) document.getElementById(subjectInputId).value = subj;
            if (textAreaId && state.lastExtractedText) document.getElementById(textAreaId).value = state.lastExtractedText;
            switchSection(targetSection);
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
        var cBtn = document.getElementById("sendExtractedToChecklistBtn");
        if (cBtn) cBtn.addEventListener("click", function () {
            transferExtracted("checklist", "checklistDocSelect", "checklistSubjectInput", "checklistSourceText");
        });
        var copyBtn = document.getElementById("copyExtractedBtn");
        if (copyBtn) copyBtn.addEventListener("click", function () {
            utils.copyText(state.lastExtractedText, copyBtn);
        });
    }

    // =========================================================================
    // Module 3: AI Notes Summarizer
    // =========================================================================

    function displaySummaryNote(note, notice, allowRegenerate) {
        state.latestSummary = note;
        var card = document.getElementById("summaryOutputCard");
        card.classList.remove("hidden");
        document.getElementById("summaryResultTitle").textContent = note.title;
        applyModeBadge(document.getElementById("summaryModeBadge"), note.generation_mode, note.provider_label);
        document.getElementById("summaryNotice").textContent =
            notice || (note.generation_mode === "demo" ? "Generated using DEMO MODE heuristics." : "Generated using Live AI.");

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
            regenBtn.classList.toggle("hidden", !(allowRegenerate && hasSource));
        }
    }

    async function loadSavedNotes() {
        try {
            var data = await utils.apiFetch("/api/notes");
            state.notes = data.notes || [];
            var listEl = document.getElementById("savedNotesList");
            if (!listEl) return;
            if (state.notes.length === 0) {
                listEl.innerHTML = '<p class="empty-state">No study notes generated yet.</p>';
                return;
            }
            listEl.innerHTML = state.notes
                .map(function (n) {
                    var badgeCls = n.generation_mode === "ai" ? "badge-ai" : "badge-demo";
                    return (
                        '<div class="item-row">' +
                        '<div class="item-main">' +
                        '<div class="inline-badges">' +
                        "<strong>" + utils.escapeHtml(n.title) + "</strong>" +
                        '<span class="mode-badge ' + badgeCls + '">' + utils.escapeHtml(n.provider_label) + "</span>" +
                        '<span class="muted">(' + utils.escapeHtml(n.subject_name) + ")</span>" +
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
                        utils.showToast("Note deleted.", "info");
                        loadSavedNotes();
                        loadDashboardOverview();
                    } catch (err) {
                        utils.showToast(err.message, "error");
                    }
                });
            });
        } catch (err) {
            utils.showToast("Failed to load notes: " + err.message, "error");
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

        utils.setButtonLoading(btn, true, "Generating Notes...");
        try {
            var data = await utils.apiFetch("/api/notes/summarize", {
                method: "POST",
                body: JSON.stringify(payload),
            });
            displaySummaryNote(data.note, data.notice, true);
            utils.showToast("Study notes generated!", "success");
            await loadSavedNotes();
            await loadDashboardOverview();
        } catch (err) {
            setAlert("summarizerError", err.message);
        } finally {
            utils.setButtonLoading(btn, false);
        }
    }

    function initSummarizerModule() {
        var form = document.getElementById("summarizerForm");
        if (form) {
            form.addEventListener("submit", function (e) {
                e.preventDefault();
                runSummarize();
            });
        }
        var regen = document.getElementById("regenerateSummaryBtn");
        if (regen) regen.addEventListener("click", runSummarize);

        var copyBtn = document.getElementById("copySummaryBtn");
        if (copyBtn) copyBtn.addEventListener("click", function () {
            if (!state.latestSummary) return;
            var txt = state.latestSummary.title + "\n\n" + state.latestSummary.summary_markdown;
            utils.copyText(txt, copyBtn);
        });

        var dlBtn = document.getElementById("downloadSummaryBtn");
        if (dlBtn) dlBtn.addEventListener("click", function () {
            if (!state.latestSummary) return;
            var txt = "# " + state.latestSummary.title + "\n\n" + state.latestSummary.summary_markdown;
            utils.downloadTextFile("study_notes.md", txt);
        });

        var listenBtn = document.getElementById("listenSummaryBtn");
        if (listenBtn) listenBtn.addEventListener("click", function () {
            if (!state.latestSummary) return;
            var plain = state.latestSummary.title + ". " + state.latestSummary.summary_markdown.replace(/[#*`]/g, "");
            document.getElementById("voiceReaderText").value = plain;
            switchSection("voice");
            speakText(plain);
        });
    }

    // =========================================================================
    // Module 4: 2-Mark Question Generator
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
        applyModeBadge(document.getElementById("twoMarkModeBadge"), data.generation_mode, data.provider_label);
        document.getElementById("twoMarkNotice").textContent =
            data.notice || (data.generation_mode === "demo" ? "Generated in DEMO MODE." : "Generated using Live AI.");

        var list = document.getElementById("twoMarkResultsList");
        list.innerHTML = state.latestTwoMark
            .map(function (q, i) {
                return (
                    '<article class="qa-card">' +
                    '<div class="qa-meta">' +
                    '<span class="tag-pill">' + utils.escapeHtml(q.subject_name) + " • " + utils.escapeHtml(q.unit_name) + "</span>" +
                    '<span class="marks-pill">2 Marks</span>' +
                    "</div>" +
                    "<h4>Q" + (i + 1) + ". " + utils.escapeHtml(q.question_text) + "</h4>" +
                    '<p class="qa-answer"><strong>Answer:</strong> ' + utils.escapeHtml(q.answer_text) + "</p>" +
                    "</article>"
                );
            })
            .join("");

        document.getElementById("regenerateTwoMarkBtn").classList.remove("hidden");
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

            // Group subject-wise and unit-wise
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
                            '<div class="qa-card compact">' +
                            '<div class="qa-top-row">' +
                            "<strong>" + utils.escapeHtml(q.question_text) + "</strong>" +
                            '<button type="button" class="btn btn-danger-outline btn-xs delete-2m-btn" data-id="' + q.id + '">Delete</button>' +
                            "</div>" +
                            "<p>" + utils.escapeHtml(q.answer_text) + "</p>" +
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
                        loadSavedTwoMark();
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
            subject_name: document.getElementById("twoMarkSubjectInput").value.trim() || "General",
            unit_name: document.getElementById("twoMarkUnitInput").value.trim() || "Unit 1",
            count: Number(document.getElementById("twoMarkCountInput").value || 6),
            source_text: document.getElementById("twoMarkSourceText").value.trim(),
        };

        utils.setButtonLoading(btn, true, "Generating Q&A...");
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
    // Module 5: Randomized MCQ Generator & Quiz Runner
    // =========================================================================

    function renderActiveQuiz(quizData) {
        state.activeQuiz = quizData;
        document.getElementById("quizResultsCard").classList.add("hidden");
        var quizCard = document.getElementById("activeQuizCard");
        quizCard.classList.remove("hidden");

        document.getElementById("activeQuizHeading").textContent = quizData.subject_name + " — Practice Quiz";
        applyModeBadge(document.getElementById("mcqModeBadge"), quizData.generation_mode, quizData.provider_label);
        document.getElementById("mcqNotice").textContent =
            quizData.notice || "Questions and options are randomized automatically.";

        var container = document.getElementById("quizQuestionsContainer");
        container.innerHTML = (quizData.questions || [])
            .map(function (q, idx) {
                var optionsHtml = (q.options || [])
                    .map(function (opt, optIdx) {
                        var inputId = "mcq_" + q.id + "_" + optIdx;
                        return (
                            '<label class="mcq-option" for="' + inputId + '">' +
                            '<input type="radio" id="' + inputId + '" name="q_' + q.id + '" value="' + utils.escapeHtml(opt) + '" required>' +
                            "<span>" + utils.escapeHtml(opt) + "</span>" +
                            "</label>"
                        );
                    })
                    .join("");

                return (
                    '<div class="quiz-question-card">' +
                    "<h4>Q" + (idx + 1) + ". " + utils.escapeHtml(q.question) + "</h4>" +
                    '<div class="mcq-options-grid">' + optionsHtml + "</div>" +
                    "</div>"
                );
            })
            .join("");
    }

    function renderQuizResults(result) {
        document.getElementById("activeQuizCard").classList.add("hidden");
        var resCard = document.getElementById("quizResultsCard");
        resCard.classList.remove("hidden");

        document.getElementById("quizScoreHeadline").textContent =
            result.subject_name + ": Scored " + result.correct_count + " / " + result.total_questions + " (" + result.score_percent + "%)";

        var reviewEl = document.getElementById("quizReviewContainer");
        reviewEl.innerHTML = (result.review || [])
            .map(function (item, idx) {
                var statusClass = item.is_correct ? "review-correct" : "review-wrong";
                var statusLabel = item.is_correct ? "Correct" : "Incorrect";
                return (
                    '<div class="quiz-question-card ' + statusClass + '">' +
                    '<div class="qa-top-row">' +
                    "<h4>Q" + (idx + 1) + ". " + utils.escapeHtml(item.question) + "</h4>" +
                    '<span class="tag-pill">' + statusLabel + "</span>" +
                    "</div>" +
                    '<p><strong>Your Answer:</strong> ' + utils.escapeHtml(item.selected_answer || "Not answered") + "</p>" +
                    '<p><strong>Correct Answer:</strong> ' + utils.escapeHtml(item.correct_answer) + "</p>" +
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
                listEl.innerHTML = '<p class="empty-state">No MCQ quiz attempts recorded yet.</p>';
                return;
            }
            listEl.innerHTML = results
                .map(function (r) {
                    return (
                        '<div class="item-row">' +
                        '<div class="item-main">' +
                        "<strong>" + utils.escapeHtml(r.subject_name) + " Quiz</strong>" +
                        '<small class="muted"> • ' + utils.escapeHtml(r.completed_at) + "</small>" +
                        "</div>" +
                        '<span class="marks-pill">' + r.correct_count + "/" + r.total_questions + " (" + r.score_percent + "%)</span>" +
                        "</div>"
                    );
                })
                .join("");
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
                    subject_name: document.getElementById("mcqSubjectInput").value.trim() || "General",
                    count: Number(document.getElementById("mcqCountInput").value || 5),
                    source_text: document.getElementById("mcqSourceText").value.trim(),
                };

                utils.setButtonLoading(btn, true, "Building Quiz...");
                try {
                    var data = await utils.apiFetch("/api/mcq/generate", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    renderActiveQuiz(data);
                    utils.showToast("Randomized MCQ quiz ready!", "success");
                } catch (err) {
                    setAlert("mcqError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var subForm = document.getElementById("quizSubmissionForm");
        if (subForm) {
            subForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                if (!state.activeQuiz) return;

                var answers = {};
                (state.activeQuiz.questions || []).forEach(function (q) {
                    var checked = subForm.querySelector('input[name="q_' + q.id + '"]:checked');
                    if (checked) answers[String(q.id)] = checked.value;
                });

                var btn = document.getElementById("submitQuizBtn");
                utils.setButtonLoading(btn, true, "Grading...");
                try {
                    var data = await utils.apiFetch("/api/mcq/submit", {
                        method: "POST",
                        body: JSON.stringify({
                            quiz_session_id: state.activeQuiz.quiz_session_id,
                            answers: answers,
                        }),
                    });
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
        }
    }

    // =========================================================================
    // Quick Revision Checklist
    // =========================================================================

    function renderChecklistData(data) {
        var summary = data.summary || { total: 0, completed: 0, pending: 0, completion_percent: 0 };
        document.getElementById("checklistSummaryText").textContent =
            summary.completed + " of " + summary.total + " topics completed (" + summary.completion_percent + "%)";
        document.getElementById("checklistPercentBadge").textContent = summary.completion_percent + "%";
        document.getElementById("checklistProgressBar").style.width = summary.completion_percent + "%";

        var container = document.getElementById("checklistContainer");
        var items = data.items || [];
        if (items.length === 0) {
            container.innerHTML = '<p class="empty-state">No checklist items yet. Generate a checklist from your notes or syllabus!</p>';
            return;
        }

        // Group Subject -> Unit
        var breakdownMap = {};
        (data.subject_breakdown || []).forEach(function (b) {
            breakdownMap[b.subject_name] = b;
        });

        var grouped = {};
        items.forEach(function (item) {
            if (!grouped[item.subject_name]) grouped[item.subject_name] = {};
            if (!grouped[item.subject_name][item.unit_name]) grouped[item.subject_name][item.unit_name] = [];
            grouped[item.subject_name][item.unit_name].push(item);
        });

        var html = [];
        Object.keys(grouped).forEach(function (subj) {
            var subjStats = breakdownMap[subj] || { completed: 0, total: 0, percent: 0 };
            html.push('<div class="checklist-subject-block">');
            html.push(
                '<div class="checklist-subject-header">' +
                "<h4>Subject: " + utils.escapeHtml(subj) + "</h4>" +
                '<span class="tag-pill">' + subjStats.completed + "/" + subjStats.total + " (" + subjStats.percent + "%)</span>" +
                "</div>"
            );

            Object.keys(grouped[subj]).forEach(function (unit) {
                html.push('<div class="checklist-unit-block">');
                html.push("<h5>" + utils.escapeHtml(unit) + "</h5>");
                html.push('<ul class="checklist-items">');
                grouped[subj][unit].forEach(function (item) {
                    var checkedAttr = item.is_completed ? "checked" : "";
                    var doneClass = item.is_completed ? "completed" : "";
                    html.push(
                        '<li class="checklist-row ' + doneClass + '">' +
                        '<label class="checklist-label">' +
                        '<input type="checkbox" class="checklist-checkbox" data-id="' + item.id + '" ' + checkedAttr + ">" +
                        "<span>" + utils.escapeHtml(item.topic_title) + "</span>" +
                        "</label>" +
                        '<button type="button" class="btn btn-danger-outline btn-xs delete-checklist-btn" data-id="' + item.id + '" aria-label="Delete topic">✕</button>' +
                        "</li>"
                    );
                });
                html.push("</ul></div>");
            });

            html.push("</div>");
        });

        container.innerHTML = html.join("");

        container.querySelectorAll(".checklist-checkbox").forEach(function (cb) {
            cb.addEventListener("change", async function () {
                try {
                    var updated = await utils.apiFetch("/api/checklist/items/" + cb.getAttribute("data-id"), {
                        method: "PATCH",
                        body: JSON.stringify({ is_completed: cb.checked }),
                    });
                    renderChecklistData(updated);
                    loadDashboardOverview();
                } catch (err) {
                    cb.checked = !cb.checked;
                    utils.showToast(err.message, "error");
                }
            });
        });

        container.querySelectorAll(".delete-checklist-btn").forEach(function (btn) {
            btn.addEventListener("click", async function () {
                try {
                    var updated = await utils.apiFetch("/api/checklist/items/" + btn.getAttribute("data-id"), {
                        method: "DELETE",
                    });
                    renderChecklistData(updated);
                    loadDashboardOverview();
                } catch (err) {
                    utils.showToast(err.message, "error");
                }
            });
        });
    }

    async function loadChecklist() {
        try {
            var data = await utils.apiFetch("/api/checklist");
            renderChecklistData(data);
        } catch (err) {
            utils.showToast("Failed to load revision checklist: " + err.message, "error");
        }
    }

    function initChecklistModule() {
        var genForm = document.getElementById("checklistGenerateForm");
        if (genForm) {
            genForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("checklistError", "");
                var btn = document.getElementById("generateChecklistBtn");
                var docId = document.getElementById("checklistDocSelect").value || null;
                var payload = {
                    document_id: docId,
                    subject_name: document.getElementById("checklistSubjectInput").value.trim() || "General",
                    source_text: document.getElementById("checklistSourceText").value.trim(),
                    source_type: docId ? "pdf" : "manual",
                };

                utils.setButtonLoading(btn, true, "Generating Checklist...");
                try {
                    var data = await utils.apiFetch("/api/checklist/generate", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    renderChecklistData(data);
                    utils.showToast("Added " + (data.added_count || 0) + " checklist topics!", "success");
                    loadDashboardOverview();
                } catch (err) {
                    setAlert("checklistError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var manualForm = document.getElementById("manualChecklistForm");
        if (manualForm) {
            manualForm.addEventListener("submit", async function (e) {
                e.preventDefault();
                var btn = document.getElementById("addManualTopicBtn");
                var payload = {
                    subject_name: document.getElementById("manualSubjectInput").value.trim() || "General",
                    unit_name: document.getElementById("manualUnitInput").value.trim() || "Unit 1",
                    topic_title: document.getElementById("manualTopicInput").value.trim(),
                };
                utils.setButtonLoading(btn, true, "Adding...");
                try {
                    var data = await utils.apiFetch("/api/checklist/items", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    renderChecklistData(data);
                    document.getElementById("manualTopicInput").value = "";
                    utils.showToast("Topic added to checklist!", "success");
                    loadDashboardOverview();
                } catch (err) {
                    utils.showToast(err.message, "error");
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }
    }

    // =========================================================================
    // Module 6: Voice Reader & Smart Dictation
    // =========================================================================

    function populateVoices() {
        var selectEl = document.getElementById("voiceSelect");
        if (!selectEl || !("speechSynthesis" in window)) return;
        var voices = window.speechSynthesis.getVoices();
        selectEl.innerHTML = '<option value="">Default Browser Voice</option>';
        voices.forEach(function (v, idx) {
            var opt = document.createElement("option");
            opt.value = String(idx);
            opt.textContent = v.name + " (" + v.lang + ")";
            selectEl.appendChild(opt);
        });
    }

    function speakText(text) {
        var statusEl = document.getElementById("voiceStatus");
        if (!("speechSynthesis" in window)) {
            if (statusEl) statusEl.textContent = "Speech Synthesis is unsupported in this browser.";
            return;
        }
        var content = (text || "").trim();
        if (!content) {
            utils.showToast("Enter or paste some text to read aloud.", "warning");
            return;
        }

        window.speechSynthesis.cancel();
        var utterance = new SpeechSynthesisUtterance(content);
        var rateEl = document.getElementById("voiceRate");
        utterance.rate = rateEl ? parseFloat(rateEl.value) : 1.0;

        var selectEl = document.getElementById("voiceSelect");
        var voices = window.speechSynthesis.getVoices();
        if (selectEl && selectEl.value !== "" && voices[Number(selectEl.value)]) {
            utterance.voice = voices[Number(selectEl.value)];
        }

        utterance.onstart = function () {
            if (statusEl) statusEl.textContent = "Reading aloud...";
        };
        utterance.onpause = function () {
            if (statusEl) statusEl.textContent = "Playback paused.";
        };
        utterance.onresume = function () {
            if (statusEl) statusEl.textContent = "Resumed reading...";
        };
        utterance.onend = function () {
            if (statusEl) statusEl.textContent = "Finished reading.";
        };
        utterance.onerror = function () {
            if (statusEl) statusEl.textContent = "Speech playback stopped or encountered an error.";
        };

        window.speechSynthesis.speak(utterance);
    }

    function initVoiceModule() {
        var unsupportedBox = document.getElementById("voiceReaderUnsupported");
        if (!("speechSynthesis" in window)) {
            if (unsupportedBox) unsupportedBox.classList.remove("hidden");
        } else {
            populateVoices();
            if (typeof window.speechSynthesis.onvoiceschanged !== "undefined") {
                window.speechSynthesis.onvoiceschanged = populateVoices;
            }
        }

        var rateEl = document.getElementById("voiceRate");
        var rateLabel = document.getElementById("voiceRateLabel");
        if (rateEl && rateLabel) {
            rateEl.addEventListener("input", function () {
                rateLabel.textContent = parseFloat(rateEl.value).toFixed(1) + "x";
            });
        }

        document.getElementById("voicePlayBtn").addEventListener("click", function () {
            speakText(document.getElementById("voiceReaderText").value);
        });
        document.getElementById("voicePauseBtn").addEventListener("click", function () {
            if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
                window.speechSynthesis.pause();
                document.getElementById("voiceStatus").textContent = "Playback paused.";
            }
        });
        document.getElementById("voiceResumeBtn").addEventListener("click", function () {
            if ("speechSynthesis" in window && window.speechSynthesis.paused) {
                window.speechSynthesis.resume();
                document.getElementById("voiceStatus").textContent = "Resumed reading...";
            }
        });
        document.getElementById("voiceStopBtn").addEventListener("click", function () {
            if ("speechSynthesis" in window) {
                window.speechSynthesis.cancel();
                document.getElementById("voiceStatus").textContent = "Stopped.";
            }
        });

        // Smart Dictation (Web Speech Recognition)
        var SpeechRec = window.SpeechRecognition || window.webkitSpeechRecognition;
        var compatAlert = document.getElementById("dictationCompatAlert");
        var toggleBtn = document.getElementById("dictateToggleBtn");
        var micDot = document.getElementById("dictateMicDot");
        var btnLabel = document.getElementById("dictateBtnLabel");
        var textarea = document.getElementById("dictationText");

        if (!SpeechRec) {
            compatAlert.textContent =
                "Browser Speech Recognition API is not supported in this browser (try Chrome, Edge, or Safari). You can still edit or paste text directly below.";
            compatAlert.classList.remove("hidden");
            toggleBtn.disabled = true;
        } else {
            var recognition = new SpeechRec();
            recognition.continuous = true;
            recognition.interimResults = true;
            state.recognition = recognition;

            var finalizedText = "";

            recognition.onstart = function () {
                state.isRecording = true;
                finalizedText = textarea.value ? textarea.value.trim() + " " : "";
                micDot.classList.remove("hidden");
                btnLabel.textContent = "Stop Dictation";
                setAlert("dictationErrorAlert", "");
            };

            recognition.onresult = function (event) {
                var interim = "";
                for (var i = event.resultIndex; i < event.results.length; i++) {
                    var transcript = event.results[i][0].transcript;
                    if (event.results[i].isFinal) {
                        finalizedText += transcript.trim() + " ";
                    } else {
                        interim += transcript;
                    }
                }
                textarea.value = (finalizedText + interim).trim();
            };

            recognition.onerror = function (event) {
                var msg = "Dictation error: " + event.error;
                if (event.error === "not-allowed" || event.error === "service-not-allowed") {
                    msg = "Microphone access denied. Please allow microphone permission in your browser settings and try again.";
                } else if (event.error === "no-speech") {
                    msg = "No speech was detected. Please check your microphone and speak clearly.";
                } else if (event.error === "audio-capture") {
                    msg = "No microphone hardware detected on this device.";
                }
                setAlert("dictationErrorAlert", msg);
            };

            recognition.onend = function () {
                state.isRecording = false;
                micDot.classList.add("hidden");
                btnLabel.textContent = "Start Dictation";
            };

            toggleBtn.addEventListener("click", function () {
                if (state.isRecording) {
                    recognition.stop();
                } else {
                    recognition.lang = document.getElementById("dictationLang").value || "en-US";
                    try {
                        recognition.start();
                    } catch (err) {
                        setAlert("dictationErrorAlert", "Could not start microphone dictation: " + err.message);
                    }
                }
            });
        }

        document.getElementById("copyDictationBtn").addEventListener("click", function () {
            utils.copyText(textarea.value, document.getElementById("copyDictationBtn"));
        });
        document.getElementById("clearDictationBtn").addEventListener("click", function () {
            textarea.value = "";
        });
        document.getElementById("dictationToSummaryBtn").addEventListener("click", function () {
            document.getElementById("summarySourceText").value = textarea.value;
            switchSection("summarizer");
        });
        document.getElementById("dictationToAnalyserBtn").addEventListener("click", function () {
            document.getElementById("analyserAnswerInput").value = textarea.value;
            switchSection("analyser");
        });
    }

    // =========================================================================
    // Module 7: AI Answer Analyser
    // =========================================================================

    function renderAnswerAnalysis(analysis) {
        var card = document.getElementById("analyserOutputCard");
        card.classList.remove("hidden");
        applyModeBadge(document.getElementById("analyserModeBadge"), analysis.generation_mode || analysis.mode, analysis.provider_label);
        document.getElementById("analyserNotice").textContent = analysis.notice || "";
        document.getElementById("analyserScoreValue").textContent = analysis.indicative_marks + " / " + analysis.max_marks;
        document.getElementById("analyserDisclaimerBox").textContent = analysis.disclaimer;

        var criteriaLabels = [
            ["relevance", "Answer Relevance"],
            ["concept_correctness", "Concept Correctness"],
            ["completeness", "Completeness (Key Points)"],
            ["grammar_clarity", "Grammar & Clarity"],
            ["explanation_quality", "Explanation Quality"],
        ];
        var scores = analysis.criteria_scores || {};
        document.getElementById("analyserCriteriaBars").innerHTML = criteriaLabels
            .map(function (pair) {
                var val = Number(scores[pair[0]] || 0);
                return (
                    '<div class="criteria-item">' +
                    '<div class="subject-progress-head">' +
                    "<span>" + pair[1] + "</span>" +
                    "<strong>" + val + "%</strong>" +
                    "</div>" +
                    '<div class="progress-track"><div class="progress-fill" style="width:' + val + '%;"></div></div>' +
                    "</div>"
                );
            })
            .join("");

        function fillBullets(elId, arr) {
            document.getElementById(elId).innerHTML = (arr || [])
                .map(function (item) {
                    return "<li>" + utils.escapeHtml(item) + "</li>";
                })
                .join("");
        }

        fillBullets("analyserStrengthsList", analysis.strengths);
        fillBullets("analyserMissingList", analysis.missing_concepts);
        fillBullets("analyserImprovementsList", analysis.suggested_improvements);

        state.lastSampleAnswer = analysis.improved_sample_answer || "";
        document.getElementById("analyserSampleAnswer").textContent = state.lastSampleAnswer;
    }

    function initAnalyserModule() {
        var form = document.getElementById("analyserForm");
        if (form) {
            form.addEventListener("submit", async function (e) {
                e.preventDefault();
                setAlert("analyserError", "");
                var btn = document.getElementById("analyseAnswerBtn");
                var payload = {
                    subject_name: document.getElementById("analyserSubjectInput").value.trim() || "General",
                    max_marks: Number(document.getElementById("analyserMarksSelect").value || 10),
                    document_id: document.getElementById("analyserDocSelect").value || null,
                    question_text: document.getElementById("analyserQuestionInput").value.trim(),
                    student_answer: document.getElementById("analyserAnswerInput").value.trim(),
                };

                utils.setButtonLoading(btn, true, "Analysing Answer...");
                try {
                    var data = await utils.apiFetch("/api/answer-analyser/evaluate", {
                        method: "POST",
                        body: JSON.stringify(payload),
                    });
                    renderAnswerAnalysis(data.analysis);
                    utils.showToast("Answer evaluation complete!", "success");
                    loadDashboardOverview();
                } catch (err) {
                    setAlert("analyserError", err.message);
                } finally {
                    utils.setButtonLoading(btn, false);
                }
            });
        }

        var copyBtn = document.getElementById("copySampleAnswerBtn");
        if (copyBtn) copyBtn.addEventListener("click", function () {
            utils.copyText(state.lastSampleAnswer, copyBtn);
        });
    }

    // =========================================================================
    // Module 8: Learning Performance Overview
    // =========================================================================

    function renderSamplePerformance(sampleRef) {
        var box = document.getElementById("samplePerformanceContent");
        if (!box || !sampleRef) return;
        var sum = sampleRef.summary;
        var subjectsHtml = (sampleRef.subject_progress || [])
            .map(function (s) {
                return (
                    '<div class="subject-progress-row">' +
                    '<div class="subject-progress-head">' +
                    "<strong>" + utils.escapeHtml(s.subject_name) + "</strong>" +
                    '<span class="muted">Topics: ' + s.completed_topics + "/" + (s.completed_topics + s.pending_topics) +
                    " • Avg MCQ: " + s.avg_quiz_score + "%</span>" +
                    "</div>" +
                    '<div class="progress-track"><div class="progress-fill" style="width:' + s.progress_percent + '%;"></div></div>' +
                    "</div>"
                );
            })
            .join("");

        box.innerHTML =
            '<div class="sample-stats-row">' +
            "<span>Sample Tests: <strong>" + sum.quizzes_taken + "</strong></span>" +
            "<span>Sample Avg Score: <strong>" + sum.average_score + "%</strong></span>" +
            "<span>Sample Completed Topics: <strong>" + sum.completed_topics + "/" + sum.total_topics + "</strong></span>" +
            "</div>" +
            '<div class="stack-list">' + subjectsHtml + "</div>";
    }

    async function loadPerformanceOverview() {
        try {
            var data = await utils.apiFetch("/api/performance");
            var sum = data.summary || {};
            document.getElementById("perfQuizzesTaken").textContent = sum.quizzes_taken || 0;
            document.getElementById("perfAvgScore").textContent = (sum.average_score || 0) + "%";
            document.getElementById("perfBestScore").textContent = (sum.best_score || 0) + "%";
            document.getElementById("perfCompletedTopics").textContent = sum.completed_topics || 0;
            document.getElementById("perfPendingTopics").textContent = sum.pending_topics || 0;
            document.getElementById("perfOverallCompletion").textContent = (sum.overall_completion_percent || 0) + "%";

            renderSubjectProgressBars(document.getElementById("perfSubjectsList"), data.subject_progress || []);
            renderActivitiesList(document.getElementById("perfActivitiesList"), data.recent_activities || []);

            var quizBox = document.getElementById("perfQuizHistoryList");
            var history = data.quiz_history || [];
            if (history.length === 0) {
                quizBox.innerHTML = '<p class="empty-state">No actual MCQ quiz scores recorded yet.</p>';
            } else {
                quizBox.innerHTML = history
                    .map(function (q) {
                        return (
                            '<div class="item-row">' +
                            '<div class="item-main">' +
                            "<strong>" + utils.escapeHtml(q.subject_name) + "</strong>" +
                            '<small class="muted"> • ' + utils.escapeHtml(q.completed_at) + "</small>" +
                            "</div>" +
                            '<span class="marks-pill">' + q.correct_count + "/" + q.total_questions + " (" + q.score_percent + "%)</span>" +
                            "</div>"
                        );
                    })
                    .join("");
            }

            state.sampleReference = data.sample_reference;
            renderSamplePerformance(state.sampleReference);
        } catch (err) {
            utils.showToast("Failed to load performance overview: " + err.message, "error");
        }
    }

    function initPerformanceModule() {
        var toggleBtn = document.getElementById("toggleSamplePerfBtn");
        var sampleCard = document.getElementById("samplePerformanceCard");
        if (toggleBtn && sampleCard) {
            toggleBtn.addEventListener("click", function () {
                state.showSamplePerformance = !state.showSamplePerformance;
                sampleCard.classList.toggle("hidden", !state.showSamplePerformance);
                toggleBtn.textContent = state.showSamplePerformance
                    ? "Hide Sample Reference Data"
                    : "Show Sample Reference Data";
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
        initMaterialsModule();
        initSummarizerModule();
        initTwoMarkModule();
        initMcqModule();
        initChecklistModule();
        initVoiceModule();
        initAnalyserModule();
        initPerformanceModule();

        // Hydrate user's persisted records from SQLite
        loadDashboardOverview();
        loadMaterials();
        loadSavedNotes();
        loadSavedTwoMark();
        loadQuizHistory();
        loadChecklist();
    });
})();
