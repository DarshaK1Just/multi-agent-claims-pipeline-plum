.PHONY: install eval test api ui samples clean

PY = .venv/bin/python

install:
	python3 -m venv .venv && $(PY) -m pip install -r requirements.txt

eval:
	$(PY) scripts/run_eval.py

test:
	$(PY) -m pytest -q

api:
	$(PY) -m uvicorn claims.api:app --reload --port 8000

ui:
	$(PY) -m streamlit run ui/streamlit_app.py

samples:
	$(PY) scripts/make_sample_docs.py

clean:
	rm -f claims.db EVAL_REPORT.json
	find . -name __pycache__ -type d -prune -exec rm -rf {} +
