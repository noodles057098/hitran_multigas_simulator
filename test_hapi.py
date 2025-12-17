import sys
print(sys.path)
try:
    import hapi
    print("Imported hapi package", hapi)
    print("Dir:", dir(hapi))
except ImportError as e:
    print("ImportError hapi:", e)

try:
    from hapi import hapi
    print("Imported hapi module", hapi)
    if hasattr(hapi, 'db_begin'):
        print("Success: db_begin found in hapi module")
except ImportError as e:
    print("ImportError from hapi import hapi:", e)
