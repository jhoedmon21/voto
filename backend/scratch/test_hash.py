from app.core.security import hash_password, verificar_password

h = hash_password('Admin.Arequipa2026')
print('hash:', h)
print('verify correct:', verificar_password('Admin.Arequipa2026', h))
print('verify wrong:', verificar_password('Cambiar123!', h))