# ChurnSense: customer churn prediction with FastAPI

## Run it
    python -m venv .venv
    source .venv/bin/activate          # Windows: .venv\Scripts\activate
    pip install -r requirements.txt
    uvicorn main:app --reload

Open http://127.0.0.1:8000 (API docs at /docs).
The model trains automatically on first start. `python model.py` retrains it and prints metrics.

## Turn on the AI advisor (optional)
Set an Anthropic API key before starting the server:

    export ANTHROPIC_API_KEY="your-key"       # PowerShell: $env:ANTHROPIC_API_KEY="your-key"

Without a key, the advisor shows a rule-based plan. With a key, the customer profile
(no ID) is sent to the Claude API. API usage is billed. `CLAUDE_MODEL` changes the model.

## Layout
    main.py       API routes, what-if analysis, batch scoring
    model.py      training, model selection, explanations, insights
    advisor.py    generative AI layer
    static/       frontend (plain HTML, CSS, JavaScript; no build step)
    data/         training data

## API
    GET  /api/meta      model metrics and data insights
    POST /api/predict   one customer as JSON
    POST /api/advice    retention plan for one customer
    POST /api/batch     CSV file as the raw request body

## Model notes
- Logistic regression, random forest and gradient boosting are compared by 5-fold ROC AUC.
- The decision threshold is tuned for F1 on training data, then measured on a 20% hold-out.
- Drivers and what-if results describe the model's behaviour, not proven cause and effect.
- Gender is not used as an input.
- This is a learning project: there is no login or rate limiting. Add both before hosting it publicly.
