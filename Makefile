.PHONY: check lint test
check: lint test

lint:
	# actionlint 1.7.12 lacks the GitHub.com reusable workflow job identity fields.
	actionlint -ignore 'property "workflow_(repository|sha|ref)" is not defined in object type' .github/workflows/*.yml examples/module-ci.yml

test:
	python3 -m unittest discover -v
