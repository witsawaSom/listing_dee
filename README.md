# Listing Dee API

FastAPI backend service for Listing Dee.

## Setup

```bash
# Create virtual environment
python -m venv .venv
source .venv/bin/activate

# Install dependencies
pip install -r requirements.txt
```

## Run

```bash
uvicorn app.main:app --reload
```

Server runs at `http://localhost:8000`

## API Docs

- Swagger UI: `http://localhost:8000/docs`
- ReDoc: `http://localhost:8000/redoc`

## Endpoints

| Method | Path | Description |
|--------|------|-------------|
| GET | `/api/v1/trends` | Get market trends |
| POST | `/api/v1/analyze-property` | Analyze a property |
| POST | `/api/v1/confirm-render` | Confirm render request |
