.PHONY: test test-verbose clean

# Runs the entire test suite using only the Python standard library -
# no pip install required. This is intentional: the domain and
# application layers have zero external dependencies by design.
test:
	python3 -m unittest discover -s tests -p "test_*.py"

test-verbose:
	python3 -m unittest discover -s tests -p "test_*.py" -v

clean:
	find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
	find . -name "*.pyc" -delete

# Once network access / pip install is available, switch to pytest for
# richer output and fixtures:
#   pip install -r requirements.txt
#   pytest tests/ -v
