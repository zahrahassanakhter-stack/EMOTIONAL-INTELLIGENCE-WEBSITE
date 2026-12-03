# EQLab — Stage 1 + Stage 2 integration files

This package replaces the assessment page, browser quiz script, PHP quiz endpoint, and FastAPI service file. It uses the uploaded `model.py`, `metadata.json`, and `best_model.pth`.

## Package contents

- `AIQuiz.html` — 30-question assessment interface.
- `quiz.js` — loads questions from PHP, validates each answer, supports Previous/Next, submits all 30 responses.
- `initial-quiz.php` — authenticated question loading, assessment session management, response persistence, AI API calls, and score/profile persistence.
- `ml/api.py` — FastAPI scoring/profile API with stable paths and reverse scoring disabled.
- `ml/model.py`, `ml/data/metadata.json`, `ml/checkpoints/best_model.pth` — supplied model assets.
- `ml/requirements.txt` — Python dependencies.

## 1. Copy files into your project

Copy/replace:
- `AIQuiz.html` into your XAMPP project root.
- `quiz.js` into your XAMPP project root.
- `initial-quiz.php` into your XAMPP project root.
- Copy the entire `ml` folder into your XAMPP project root.

Keep your existing:
- `initiate.php` (the uploaded connection file is compatible).
- `style.css` and `images/` folder.
- login/register code that sets `$_SESSION['logged_in']` and `$_SESSION['user_id']`.

The `dashboard.html` file is not changed in these two stages.

## 2. Database requirements

Import `eqlab_db (1).sql` into phpMyAdmin if you have not already done so.

The integration expects:
- `questions` IDs 1–30 to be the 30 Likert assessment items, each with `scale_min=1` and `scale_max=5`.
- `assessment_sessions` to contain `session_id`, `user_id`, `started_at`, `completed_at`, `is_complete`.
- `responses`, `scores`, and `eq_profiles` to match the supplied SQL schema.

No new database tables or columns are required by these files.

## 3. Start the AI service

Open a terminal in the `ml` folder:

```bash
cd C:\xampp\htdocs\YOUR_PROJECT\ml
py -m venv .venv
.venv\Scripts\activate
py -m pip install -r requirements.txt
py -m uvicorn api:app --host 127.0.0.1 --port 8000
```

If `py` is not available, use `python` instead.

Check in a browser:
`http://127.0.0.1:8000/`

Expected response includes `"status": "running"` and `"model_loaded": true`.

The model is loaded during FastAPI startup. If startup fails, check that `model.py`, `data/metadata.json`, and `checkpoints/best_model.pth` are in the exact folders shown above.

## 4. Start XAMPP and test

1. Start Apache and MySQL in XAMPP.
2. Confirm the database name in `initiate.php` is `eqlab_db`.
3. Log in through your existing login page.
4. Open `http://localhost/YOUR_PROJECT/AIQuiz.html`.
5. Complete all 30 questions and submit.
6. Check phpMyAdmin:
   - `responses`: 30 rows for the completed session.
   - `scores`: 15 facet rows + 5 domain rows for that session.
   - `eq_profiles`: 1 AI profile row.
   - `assessment_sessions`: `is_complete = 1`.

PHP cURL must be enabled. In XAMPP's `php.ini`, enable `extension=curl` (remove the leading semicolon), restart Apache, and check `phpinfo()` if the AI connection reports cURL is unavailable.

## Important scoring / research notes

- Reverse scoring is deliberately disabled. PHP sends `is_reverse: false` for every item, and the API preserves the participant's raw 1–5 responses.
- The model metadata expects a different input order from the SQL question order. `initial-quiz.php` reorders inputs to the model's metadata order: IDs `1–6, 19–24, 7–12, 13–18, 25–30`.
- The five domains and 15 facets are those named in the supplied metadata. This mapping is inherited from the supplied model assets; it is not independently validated here.
- The API's percentile calculation uses fixed training-distribution parameters in the supplied API. Treat percentile and model outputs as experimental until the training data, target labels, and validation methodology are documented.
- The archetype/profile output is an algorithmic result, not a clinical diagnosis or a validated psychological classification.

## Troubleshooting

- `Please login first`: your login code must set `$_SESSION['logged_in'] = true` and `$_SESSION['user_id']`.
- `Could not connect to the AI service`: start Uvicorn and check `http://127.0.0.1:8000/`.
- `Expected 30 assessment questions`: check that question IDs 1–30 exist and have valid 1–5 scales.
- `AI model is not loaded`: inspect the Uvicorn terminal for checkpoint or metadata path errors.
- HTTP 500 from AI: inspect the Uvicorn terminal traceback. Do not silently ignore the error; the PHP transaction will not save a partial assessment.
