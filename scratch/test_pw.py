from playwright.sync_api import sync_playwright

p = sync_playwright().start()
print('Chromium:', p.chromium.executable_path)
print('Firefox:', p.firefox.executable_path)
print('WebKit:', p.webkit.executable_path)
p.stop()