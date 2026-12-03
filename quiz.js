(() => {
  "use strict";

  const TOTAL_QUESTIONS = 30;
  let questions = [];
  let currentIndex = 0;
  const answers = {};

  const questionText = document.getElementById("quiz-questions");
  const questionNumber = document.getElementById("question-number");
  const questionCount = document.getElementById("question_count");
  const progressBar = document.querySelector(".questionbar .fill");
  const backButton = document.querySelector(".backtoold");
  const nextButton = document.querySelector(".nextstatement");
  const errorBox = document.getElementById("quiz-error");
  const optionContainer = document.getElementById("answer-options");

  // Stop with a clear message if AIQuiz.html does not contain the elements this script needs.
  const requiredElements = [
    ["#quiz-questions", questionText], ["#question-number", questionNumber],
    ["#question_count", questionCount], [".questionbar .fill", progressBar],
    [".backtoold", backButton], [".nextstatement", nextButton],
    ["#quiz-error", errorBox], ["#answer-options", optionContainer]
  ];
  const missing = requiredElements.filter(([, el]) => !el).map(([sel]) => sel);
  if (missing.length) {
    const message = "AIQuiz.html is missing: " + missing.join(", ") + ". Use the AIQuiz.html from the setup package.";
    console.error("EQLab quiz: " + message);
    (errorBox || questionText || document.body).textContent = message;
    return;
  }

  function showError(message) {
    errorBox.textContent = message || "";
  }

  // Read a PHP reply as JSON, and explain what went wrong when it is not JSON.
  async function readJson(response) {
    const raw = await response.text();
    try {
      return JSON.parse(raw);
    } catch (e) {
      const start = raw.trim().slice(0, 150).replace(/\s+/g, " ");
      throw new Error("initial-quiz.php did not return JSON (HTTP " + response.status + "). Server said: " + (start || "(empty reply)"));
    }
  }

  function networkMessage(error) {
    return error instanceof TypeError
      ? "Cannot reach initial-quiz.php. Open this page through Apache (http://localhost/YOUR_PROJECT/AIQuiz.html), not by double-clicking the file or using Live Server."
      : error.message;
  }

  function renderQuestion() {
    const question = questions[currentIndex];
    if (!question) return;

    questionText.textContent = question.question_text;
    questionNumber.textContent = `Question ${currentIndex + 1}`;
    questionCount.textContent = String(currentIndex + 1);
    progressBar.style.width = `${((currentIndex + 1) / TOTAL_QUESTIONS) * 100}%`;

    const min = Number(question.scale_min);
    const max = Number(question.scale_max);
    const selected = answers[question.question_id];

    optionContainer.innerHTML = "";
    const labels = {
      1: "Strongly disagree",
      2: "Disagree",
      3: "Neither agree nor disagree",
      4: "Agree",
      5: "Strongly agree"
    };

    for (let value = min; value <= max; value += 1) {
      const label = document.createElement("label");
      const radio = document.createElement("input");
      const span = document.createElement("span");

      radio.type = "radio";
      radio.name = "answer";
      radio.value = String(value);
      radio.checked = Number(selected) === value;
      span.textContent = labels[value] || String(value);
      label.append(radio, span);

      radio.addEventListener("change", () => {
        answers[question.question_id] = value;
        showError("");
        renderQuestion();
      });
      optionContainer.appendChild(label);
    }

    backButton.disabled = currentIndex === 0;
    nextButton.disabled = selected === undefined;
    nextButton.textContent = currentIndex === questions.length - 1 ? "Submit assessment" : "Next";
  }

  async function loadQuestions() {
    try {
      const response = await fetch("initial-quiz.php?action=questions", {
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
      });
      const data = await readJson(response);
      if (!response.ok) throw new Error(data.error || "Unable to load the assessment.");

      if (!Array.isArray(data.questions) || data.questions.length !== TOTAL_QUESTIONS) {
        throw new Error("The assessment must contain exactly 30 questions. Please contact the administrator.");
      }

      questions = data.questions;
      renderQuestion();
    } catch (error) {
      questionText.textContent = "Assessment could not be loaded.";
      showError(networkMessage(error));
    }
  }

  backButton.addEventListener("click", () => {
    if (currentIndex > 0) {
      currentIndex -= 1;
      showError("");
      renderQuestion();
    }
  });

  nextButton.addEventListener("click", async () => {
    const question = questions[currentIndex];
    if (!question || answers[question.question_id] === undefined) {
      showError("Please select an answer before continuing.");
      return;
    }

    if (currentIndex < questions.length - 1) {
      currentIndex += 1;
      showError("");
      renderQuestion();
      return;
    }

    nextButton.disabled = true;
    backButton.disabled = true;
    nextButton.textContent = "Submitting…";
    showError("");

    try {
      const response = await fetch("initial-quiz.php?action=submit", {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify({ answers })
      });
      const data = await readJson(response);
      if (!response.ok) throw new Error(data.error || "Assessment submission failed.");

      window.location.href = "results.php?session=" + encodeURIComponent(data.session_id);
    } catch (error) {
      showError(networkMessage(error));
      nextButton.disabled = false;
      backButton.disabled = currentIndex === 0;
      nextButton.textContent = "Submit assessment";
    }
  });

  loadQuestions();
})();
