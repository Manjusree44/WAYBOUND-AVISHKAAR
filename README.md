# WAYBOUND – Run Guide for Panel Members

## 1. Project Overview
WAYBOUND is a tourism discovery platform that helps users discover destinations, local food, GI-tagged products, cultural experiences and hidden gems across India.

## 2. Requirements
- Python 3
- VS Code (optional)
- Internet connection

## 3. Download the Project
Clone the repository:

```bash
git clone https://github.com/Manjusree44/WAYBOUND.git
cd WAYBOUND
```

Or download the project ZIP and extract it.

## 4. Run the Backend

Open the project folder in VS Code and open Terminal.

Run the following combined command:

```bash
python3 -m venv .venv && source .venv/bin/activate && python3 -m pip install -r requirements.txt && python3 -m uvicorn main:app --reload
```

Backend runs at:

http://localhost:8000

API documentation:

http://localhost:8000/docs

## 5. Run the Frontend

Open a second terminal in VS Code.

```bash
python3 -m http.server 5500 --directory frontend --bind ::
```

Frontend runs at:

http://localhost:5500

## 6. Access WAYBOUND

Open your browser and visit:

http://localhost:5500

## 7. Test the API

Open:

http://localhost:8000/docs

Use the interactive Swagger documentation to explore and test the backend API endpoints.

## 8. Automated Testing

Run:

```bash
python3 -m pytest -q
```

The current tested project version passed all 22 automated test cases.

## 9. Stop the Servers

Press `Control + C` in each terminal to stop the backend and frontend servers.

---

**WAYBOUND – Discover India Beyond the Ordinary.**
