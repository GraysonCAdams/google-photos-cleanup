.PHONY: setup build serve dev clean

# ── Setup ──

setup: setup-backend setup-extension

setup-backend:
	cd backend && python3.11 -m venv .venv && .venv/bin/pip install -e ".[iqa]"

setup-extension:
	cd extension && npm install

# ── Build ──

build: build-extension

build-extension:
	cd extension && npm run build

# ── Run ──

serve:
	cd backend && .venv/bin/gpclean serve

dev: build-extension
	@echo "Extension built at extension/dist/ — load as unpacked extension in chrome://extensions"
	@echo "Starting backend..."
	cd backend && .venv/bin/gpclean serve

# ── Clean ──

clean:
	rm -rf extension/dist
	rm -rf backend/.venv
	rm -rf backend/*.egg-info
