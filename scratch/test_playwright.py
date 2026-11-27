try:
    import playwright
    print("Playwright OK")
except ImportError as e:
    print(f"Playwright NOT installed: {e}")