(() => {
  "use strict";

  const DOMAIN_LABELS = {
    emotional_regulation: "Emotional Regulation",
    task_performance: "Task Performance",
    collaboration: "Collaboration",
    open_mindedness: "Open-Mindedness",
    engagement_with_others: "Engagement with Others"
  };

  const DOMAIN_ICONS = {
    emotional_regulation: "fa-heart-pulse",
    task_performance: "fa-bullseye",
    collaboration: "fa-people-group",
    open_mindedness: "fa-lightbulb",
    engagement_with_others: "fa-comments"
  };

  let csrfToken = "";
  const byId = (id) => document.getElementById(id);

  function labelFor(key) {
    return DOMAIN_LABELS[key] || String(key || "").replaceAll("_", " ").replace(/\b\w/g, (c) => c.toUpperCase());
  }

  function safeScore(value) {
    const score = Number(value);
    return Number.isFinite(score) ? Math.max(0, Math.min(100, score)) : null;
  }

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (char) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#039;"
    }[char]));
  }

  function domainIconHtml(key) {
    const icon = DOMAIN_ICONS[key] || "fa-star";
    return `<span class="dashboard-domain-icon"><i class="fa-solid ${icon}" aria-hidden="true"></i></span>`;
  }

  function showMessage(message, isError = false) {
    const node = byId("profileMessage");
    if (!node) return;
    node.textContent = message;
    node.classList.toggle("error", isError);
    node.classList.toggle("success", !isError && Boolean(message));
  }

  function formatDate(value) {
    if (!value) return "Date unavailable";
    const date = new Date(String(value).replace(" ", "T"));
    if (Number.isNaN(date.getTime())) return String(value);
    return date.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
  }

  async function loadDashboardData() {
    try {
      const response = await fetch("get_dashboard_data.php", {
        method: "GET",
        credentials: "same-origin",
        cache: "no-store",
        headers: { Accept: "application/json" }
      });
      const data = await response.json();
      if (response.status === 401) {
        window.location.href = "login.html";
        return;
      }
      if (!response.ok || !data.success) {
        throw new Error(data.message || "Could not load dashboard information.");
      }

      csrfToken = data.csrf_token || "";
      const user = data.user || {};
      document.querySelectorAll(".u_name").forEach((node) => {
        node.textContent = user.full_name || "EQLab user";
      });
      if (byId("emailaddress")) byId("emailaddress").textContent = user.email || "—";
      if (byId("profileAge")) byId("profileAge").textContent = user.age ? String(user.age) : "Not provided";
      if (byId("testsTaken")) byId("testsTaken").textContent = `${data.tests_taken || 0} completed`;

          if (byId("editFullName")) {
            byId("editFullName").value = user.full_name || "";
          }

          if (byId("editAge")) {
            byId("editAge").value = user.age || "";
          }

          if (byId("editGender")) {
            byId("editGender").value = user.gender || "";
          }

      [
        ["assessment", () => renderAssessment(data.latest_assessment, data.domain_scores || [], data.assessment_history || [])],
        ["quiz", () => renderQuizProgress(data.quiz_history || [], data.latest_quiz || null)],
        ["lessons", () => renderLessonProgress(data.lesson_progress || {}, data.activity_history || [])]
      ].forEach(([name, run]) => {
        try { run(); } catch (renderError) { console.error("EQLab " + name + " section:", renderError); }
      });
    } catch (error) {
      console.error("EQLab dashboard:", error);
      const targets = ["domainScoreList", "assessmentHistoryChart", "quizProgressChart", "lessonProgressChart"];
      targets.forEach((id) => { if (byId(id)) byId(id).innerHTML = `<p class="dashboard-empty">${escapeHtml(error.message)}</p>`; });
    }
  }

  function renderAssessment(assessment, domainScores, assessmentHistory) {
    const circle = document.querySelector(".circle");
    const circleText = document.querySelector(".circle .inner");
    const caption = byId("overallCaption");
    const eqLevel = byId("eqlevel");
    const score = assessment ? safeScore(assessment.overall_score) : null;

    if (!assessment || score === null) {
      if (circle) circle.style.background = "#e8e6e6";
      if (circleText) circleText.textContent = "—";
      if (caption) caption.textContent = "Complete an assessment to see your model score.";
      if (eqLevel) eqLevel.textContent = "Not assessed";
      if (byId("latestResultLink")) byId("latestResultLink").hidden = true;
      if (byId("assessmentProgressMetric")) byId("assessmentProgressMetric").textContent = "—";
      if (byId("assessmentProgressDate")) byId("assessmentProgressDate").textContent = "No completed assessment is saved yet.";
      renderDomainRows([]);
      renderAssessmentHistory(assessmentHistory || []);
      return;
    }

    if (circle) {
      circle.style.background = `conic-gradient(from -90deg, #5c8a3c 0%, #5c8a3c ${score}%, #e8e6e6 ${score}%, #e8e6e6 100%)`;
    }
    if (circleText) circleText.textContent = `${score.toFixed(1)}`;
    if (caption) caption.textContent = "Latest EQLab model output";
    if (eqLevel) eqLevel.textContent = `${score.toFixed(1)} / 100`;
    if (byId("assessmentProgressMetric")) byId("assessmentProgressMetric").textContent = `${score.toFixed(1)} / 100`;
    if (byId("assessmentProgressDate")) byId("assessmentProgressDate").textContent = `Latest completed assessment: ${formatDate(assessment.completed_at)}`;
    renderDomainRows(domainScores);
    renderAssessmentHistory(assessmentHistory || []);

    const resultLink = byId("latestResultLink");
    const resultAnchor = byId("openLatestResults");
    if (resultLink && resultAnchor) {
      resultAnchor.href = `results.php?session=${encodeURIComponent(assessment.session_id)}`;
      resultLink.hidden = false;
    }
  }

  function renderDomainRows(domainScores) {
    const list = byId("domainScoreList");
    const cards = byId("domainProgressCards");
    if (!list || !cards) return;

    if (!Array.isArray(domainScores) || domainScores.length === 0) {
      list.innerHTML = '<p class="dashboard-empty">No domain scores saved for the latest assessment.</p>';
      cards.innerHTML = '<p class="dashboard-empty">Your domain summaries will appear after an assessment.</p>';
      return;
    }

    const rows = domainScores.map((item) => ({
      key: item.domain,
      label: labelFor(item.domain),
      score: safeScore(item.score)
    }));

    list.innerHTML = rows.map((item) => {
      const value = item.score === null ? "Not available" : `${item.score.toFixed(1)} / 100`;
      const width = item.score === null ? 0 : item.score;
      return `<div class="dashboard-domain-row"><div class="dashboard-domain-label"><strong>${domainIconHtml(item.key)}${escapeHtml(item.label)}</strong><span>${value}</span></div><div class="dashboard-track"><div class="dashboard-fill" style="width:${width}%"></div></div></div>`;
    }).join("");

    cards.innerHTML = rows.map((item) => {
      const value = item.score === null ? "Not available" : `${item.score.toFixed(1)} / 100`;
      return `<article class="stage-domain-card">${domainIconHtml(item.key)}<h5>${escapeHtml(item.label)}</h5><p>${value}</p></article>`;
    }).join("");
  }

 function renderAssessmentHistory(history) {
    const host = byId("assessmentHistoryChart");
    if (!host) return;
    const valid = (Array.isArray(history) ? history : [])
      .filter((item) => safeScore(item.overall_score) !== null)
      .slice(-6);

    if (!valid.length) {
      host.innerHTML = '<p class="dashboard-empty">No historical overall assessment scores are available yet.</p>';
      if (byId("assessmentHistoryNote")) byId("assessmentHistoryNote").textContent = "Complete another assessment to build your progress history.";
      return;
    }

    const latest = valid[valid.length - 1];
    if (byId("assessmentHistoryNote")) {
      byId("assessmentHistoryNote").textContent = `${valid.length} most recent completed assessment${valid.length === 1 ? "" : "s"}. Scores are shown on a 0–100 scale.`;
    }
    host.innerHTML = `<div class="assessment-bars" role="img" aria-label="Bar chart showing overall scores from recent completed assessments">${valid.map((item, index) => {
      const value = safeScore(item.overall_score);
      const date = formatDate(item.completed_at);
      return `<div class="assessment-bar-item">
        <strong class="assessment-bar-value">${value.toFixed(1)}</strong>
        <div class="assessment-bar-track"><span class="${index === valid.length - 1 ? "latest" : ""}" style="height:${value}%"></span></div>
        <b>Assessment ${index + 1}</b>
        <small>${escapeHtml(date)}</small>
      </div>`;
    }).join("")}</div>`;
  }

  function renderQuizProgress(history, latest) {
    const chart = byId("quizProgressChart");
    if (!chart) return;
    const valid = (Array.isArray(history) ? history : []).filter((item) => safeScore(item.score) !== null);
    if (!valid.length || !latest) {
      chart.innerHTML = '<p class="dashboard-empty">No scored quiz attempts have been recorded yet.</p>';
      if (byId("quizProgressMetric")) byId("quizProgressMetric").textContent = "No attempts";
      if (byId("quizProgressNote")) byId("quizProgressNote").textContent = "Complete a quiz to see its saved score here.";
      return;
    }
    const score = safeScore(latest.score);
    if (byId("quizProgressMetric")) byId("quizProgressMetric").textContent = `${score.toFixed(1)} / 100`;
    if (byId("quizProgressNote")) byId("quizProgressNote").textContent = `Latest recorded attempt: ${formatDate(latest.logged_at)}. Scores are displayed as stored in progress_logs.`;
    chart.innerHTML = `<div class="quiz-bars">${valid.map((item, index) => {
      const value = safeScore(item.score);
      return `<div class="quiz-bar-item"><div class="quiz-bar-value">${value.toFixed(1)}</div><div class="quiz-bar-track"><div class="quiz-bar-fill" style="height:${value}%"></div></div><span>Attempt ${index + 1}</span><small>${escapeHtml(formatDate(item.logged_at))}</small></div>`;
    }).join("")}</div>`;
  }

  function renderLessonProgress(progress, activityHistory) {
    const chart = byId("lessonProgressChart");
    if (!chart) return;
    const completed = Math.max(0, Number(progress.completed) || 0);
    const started = Math.max(0, Number(progress.started) || 0);
    const total = Math.max(0, Number(progress.total) || 0);
    const remaining = Math.max(0, total - completed);
    if (byId("lessonProgressMetric")) byId("lessonProgressMetric").textContent = total ? `${completed} / ${total} completed` : `${completed} completed`;
    if (completed === 0 && started === 0 && !(Array.isArray(activityHistory) && activityHistory.length)) {
      chart.innerHTML = '<p class="dashboard-empty">No lesson or learning activity has been recorded yet.</p>';
      if (byId("activitySummary")) byId("activitySummary").innerHTML = "";
      return;
    }
    const percent = total ? Math.min(100, completed / total * 100) : 0;
    chart.innerHTML = `<div class="lesson-progress-numbers"><div><strong>${completed}</strong><span>Completed lessons</span></div><div><strong>${started}</strong><span>Lessons started</span></div><div><strong>${total || "—"}</strong><span>Lessons available</span></div></div><div class="lesson-progress-track" role="img" aria-label="${completed} of ${total} lessons completed"><div style="width:${percent}%"></div></div><div class="lesson-progress-legend"><span><i class="legend-completed"></i>Completed (${completed})</span><span><i class="legend-remaining"></i>Not recorded as completed (${remaining})</span></div>`;

    const totals = { lesson_started: 0, lesson_completed: 0, quiz_attempted: 0, quiz_passed: 0 };
    (Array.isArray(activityHistory) ? activityHistory : []).forEach((item) => {
      if (Object.prototype.hasOwnProperty.call(totals, item.action)) totals[item.action] += Number(item.total) || 0;
    });
    const summary = [
      ["Lessons started", totals.lesson_started], ["Lessons completed", totals.lesson_completed],
      ["Quiz attempts", totals.quiz_attempted], ["Quizzes passed", totals.quiz_passed]
    ];
    if (byId("activitySummary")) byId("activitySummary").innerHTML = summary.map(([label, value]) => `<div class="activity-summary-item"><strong>${value}</strong><span>${label}</span></div>`).join("");
    if (byId("lessonProgressNote")) byId("lessonProgressNote").textContent = progress.last_activity ? `Last recorded lesson activity: ${formatDate(progress.last_activity)}.` : "Counts are based on the lesson events saved in your progress log.";
  }

  function initProgressTabs() {
    const tabs = Array.from(document.querySelectorAll("[data-progress-tab]"));
    const views = Array.from(document.querySelectorAll("[data-progress-view]"));
    function activate(name) {
      tabs.forEach((tab) => {
        const active = tab.dataset.progressTab === name;
        tab.classList.toggle("active", active);
        tab.setAttribute("aria-pressed", String(active));
      });
      views.forEach((view) => {
        const active = view.dataset.progressView === name;
        view.classList.toggle("active", active);
        view.hidden = !active;
      });
    }
    tabs.forEach((tab, index) => {
      tab.addEventListener("click", () => activate(tab.dataset.progressTab));
      tab.addEventListener("keydown", (event) => {
        if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(event.key)) return;
        event.preventDefault();
        let next = index;
        if (event.key === "ArrowDown") next = (index + 1) % tabs.length;
        if (event.key === "ArrowUp") next = (index - 1 + tabs.length) % tabs.length;
        if (event.key === "Home") next = 0;
        if (event.key === "End") next = tabs.length - 1;
        tabs[next].focus();
        activate(tabs[next].dataset.progressTab);
      });
    });
  }

async function saveProfile(event) {
    event.preventDefault();
    showMessage("Saving…");

    const formData = new FormData();

    formData.append("full_name", byId("editFullName").value.trim());
    formData.append("age", byId("editAge").value.trim());
    formData.append("gender", byId("editGender").value);
    formData.append("csrf_token", csrfToken);

    // Attach profile picture if selected
    const pictureInput = byId("editPicture");

    if (pictureInput && pictureInput.files.length > 0) {
        formData.append("picture", pictureInput.files[0]);
    }

    try {
        const response = await fetch("update_profile.php", {
            method: "POST",
            credentials: "same-origin",
            headers: {
                "Accept": "application/json"
            },
            body: formData
        });

        const responseText = await response.text();

        let data;

        try {
            data = JSON.parse(responseText);
        } catch (error) {
            console.error("Server response:", responseText);
            throw new Error("Server returned HTML instead of JSON. Check the PHP endpoint.");
        }

        if (response.status === 401) {
            window.location.href = "login.html";
            return;
        }

        if (!response.ok || !data.success) {
            throw new Error(data.message || "Profile update failed.");
        }

        // Update profile information
        document.querySelectorAll(".u_name").forEach((node) => {
            node.textContent = data.user.full_name;
        });

        byId("emailaddress").textContent = data.user.email;

        byId("profileAge").textContent =
            data.user.age ? String(data.user.age) : "Not provided";

        // Update avatar
        const avatar = byId("profilePicture") ||
                       byId("profileImage") ||
                       byId("userAvatar");

        if (avatar && data.avatar_url) {
            avatar.src = data.avatar_url;
        }

        // Clear selected image
        if (pictureInput) {
            pictureInput.value = "";
        }

        showMessage(data.message, false);

    } catch (error) {
        console.error("Profile update error:", error);
        showMessage(error.message, true);
    }
}

  function init() {
    const toggle = byId("editProfileToggle");
    const form = byId("editProfileForm");
    if (toggle && form) {
      toggle.addEventListener("click", () => {
        form.hidden = !form.hidden;
        toggle.textContent = form.hidden ? "Edit profile" : "Close profile editor";
      });
      form.addEventListener("submit", saveProfile);
    }
      initProgressTabs();
    loadDashboardData();

    const menu = byId("menuitem");
    const close = byId("cross");
    const nav = document.querySelector("header nav");
    if (menu && nav) menu.addEventListener("click", () => nav.classList.add("nav-open"));
    if (close && nav) close.addEventListener("click", () => nav.classList.remove("nav-open"));
  }

  window.logout = function logout() { window.location.href = "logout.php"; };
  window.gotoAipage = function gotoAipage(type) { window.location.href = "AIcontent.html?tab=" + encodeURIComponent(type); };
  document.addEventListener("DOMContentLoaded", init);
})();
