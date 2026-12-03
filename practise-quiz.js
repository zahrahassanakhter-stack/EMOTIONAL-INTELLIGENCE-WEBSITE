(() => {
  "use strict";

  const API_URL = "practice_quiz.php";
  const QUESTION_COUNT = 5;

  const startSection = document.getElementById("quiz-start");
  const quizStage = document.getElementById("quiz-stage");
  const resultsSection = document.getElementById("quiz-results");
  const generateButton = document.getElementById("generateQuizButton");
  const startMessage = document.getElementById("start-message");
  const questionText = document.getElementById("quiz-questions");
  const questionNumber = document.getElementById("question-number");
  const questionCount = document.getElementById("question_count");
  const totalCount = document.getElementById("total-count");
  const progressWrap = document.getElementById("quiz-progress");
  const progressFill = document.getElementById("progress-fill");
  const optionContainer = document.getElementById("answer-options");
  const errorBox = document.getElementById("quiz-error");
  const backButton = document.getElementById("backButton");
  const nextButton = document.getElementById("nextButton");
  const tryAgainButton = document.getElementById("tryAgainButton");

  let questions = [];
  let answers = {};
  let currentIndex = 0;
  let quizToken = "";
  let csrfToken = "";
  let quizTitle = "";

  async function readJson(response) {
    const raw = await response.text();
    try {
      return JSON.parse(raw);
    } catch (error) {
      throw new Error(
        "The PHP endpoint did not return JSON. Check that Apache/PHP is running and open this page through http://localhost/your-project/quiz.html. Server response: " +
        raw.trim().slice(0, 180)
      );
    }
  }

  function setMessage(element, message) {
    element.textContent = message || "";
  }

  async function generateQuiz() {
    generateButton.disabled = true;
    generateButton.textContent = "Generating your quiz...";
    setMessage(startMessage, "Checking your latest assessment and preparing questions.");

    try {
      const response = await fetch(`${API_URL}?action=generate`, {
        method: "POST",
        credentials: "same-origin",
        headers: { "Accept": "application/json" }
      });
      const data = await readJson(response);

      if (!response.ok || !data.success) {
        throw new Error(data.message || "Could not generate the practice quiz.");
      }

      if (!Array.isArray(data.questions) || data.questions.length !== QUESTION_COUNT) {
        throw new Error("The AI response did not contain five valid questions. Please try again.");
      }

      questions = data.questions;
      quizToken = data.quiz_token;
      csrfToken = data.csrf_token;
      quizTitle = data.title || "Your personalised practice quiz";
      answers = {};
      currentIndex = 0;

      document.getElementById("quiz-title").textContent = quizTitle;
      document.getElementById("focus-label").textContent = data.focus_label || "Personalised practice";
      totalCount.textContent = String(questions.length);
      progressWrap.hidden = false;
      startSection.hidden = true;
      resultsSection.hidden = true;
      quizStage.hidden = false;
      renderQuestion();
    } catch (error) {
      setMessage(startMessage, error.message);
    } finally {
      generateButton.disabled = false;
      generateButton.textContent = "Generate my practice quiz";
    }
  }

  function renderQuestion() {
    const question = questions[currentIndex];
    if (!question) return;

    questionNumber.textContent = `Question ${currentIndex + 1}`;
    questionCount.textContent = String(currentIndex + 1);
    progressFill.style.width = `${((currentIndex + 1) / questions.length) * 100}%`;
    questionText.textContent = question.question;
    optionContainer.replaceChildren();

    ["A", "B", "C", "D"].forEach((key) => {
      const label = document.createElement("label");
      const radio = document.createElement("input");
      const span = document.createElement("span");

      radio.type = "radio";
      radio.name = "practice-answer";
      radio.value = key;
      radio.checked = answers[currentIndex] === key;
      span.textContent = `${key}. ${question.options[key]}`;
      if (radio.checked) label.classList.add("selected");

      radio.addEventListener("change", () => {
        answers[currentIndex] = key;
        setMessage(errorBox, "");
        renderQuestion();
      });

      label.append(radio, span);
      optionContainer.appendChild(label);
    });

    backButton.disabled = currentIndex === 0;
    nextButton.disabled = !answers.hasOwnProperty(currentIndex);
    nextButton.textContent = currentIndex === questions.length - 1 ? "Submit answers" : "Next";
    setMessage(errorBox, "");
  }

  function showResults(data) {
    quizStage.hidden = true;
    progressWrap.hidden = true;
    resultsSection.hidden = false;

    document.getElementById("score-percent").textContent = `${data.score}%`;
    document.getElementById("score-detail").textContent =
      `${data.correct} correct out of ${data.total}`;
    document.getElementById("result-heading").textContent =
      data.score >= 80 ? "Good work!" : "Keep practising";
    document.getElementById("result-summary").textContent =
      `Your ${data.focus_label || "practice"} result has been saved to your EQLab progress. Review the explanations below to learn from each answer.`;

    const review = document.getElementById("answer-review");
    review.replaceChildren();

    data.results.forEach((item, index) => {
      const card = document.createElement("article");
      card.className = `review-item ${item.is_correct ? "correct" : "incorrect"}`;

      const heading = document.createElement("h3");
      heading.textContent = `${index + 1}. ${item.question}`;

      const chosen = document.createElement("p");
      chosen.textContent = `Your answer: ${item.selected_label || "Not answered"}`;

      const correct = document.createElement("p");
      correct.textContent = `Best answer: ${item.correct_label}`;

      const explanation = document.createElement("p");
      explanation.textContent = item.explanation;

      card.append(heading, chosen, correct, explanation);
      review.appendChild(card);
    });
  }

  async function submitQuiz() {
    nextButton.disabled = true;
    backButton.disabled = true;
    nextButton.textContent = "Saving...";
    setMessage(errorBox, "");

    try {
      const response = await fetch(`${API_URL}?action=submit`, {
        method: "POST",
        credentials: "same-origin",
        headers: {
          "Content-Type": "application/json",
          "Accept": "application/json"
        },
        body: JSON.stringify({
          quiz_token: quizToken,
          csrf_token: csrfToken,
          answers
        })
      });

      const data = await readJson(response);
      if (!response.ok || !data.success) {
        throw new Error(data.message || "Could not save your quiz result.");
      }
      showResults(data);
    } catch (error) {
      setMessage(errorBox, error.message);
      nextButton.disabled = false;
      backButton.disabled = currentIndex === 0;
      nextButton.textContent = "Submit answers";
    }
  }

  generateButton.addEventListener("click", generateQuiz);

  backButton.addEventListener("click", () => {
    if (currentIndex > 0) {
      currentIndex -= 1;
      renderQuestion();
    }
  });

  nextButton.addEventListener("click", async () => {
    if (!Object.prototype.hasOwnProperty.call(answers, currentIndex)) {
      setMessage(errorBox, "Select an answer before continuing.");
      return;
    }

    if (currentIndex < questions.length - 1) {
      currentIndex += 1;
      renderQuestion();
    } else {
      await submitQuiz();
    }
  });

  tryAgainButton.addEventListener("click", () => {
    questions = [];
    answers = {};
    quizToken = "";
    csrfToken = "";
    resultsSection.hidden = true;
    startSection.hidden = false;
    progressWrap.hidden = true;
    setMessage(startMessage, "");
  });
})();
