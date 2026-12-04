.PHONY: run test serve docker-run
run: ## tests + full benchmark (needs only: pip install -r requirements.txt)
	python -m pytest -q && python -m src.eval.run
test:
	python -m pytest -q
serve:
	python -m uvicorn src.main:app --reload
docker-run:
	docker build -t voiceguard . && docker run --rm voiceguard
