import importlib.util

# Saved-plan tests need the database models (pip install -e db, Python 3.12+)
collect_ignore = [] if importlib.util.find_spec("noshow_db") else ["test_database_plan.py"]
