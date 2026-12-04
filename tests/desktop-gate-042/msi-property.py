"""Read a property from an MSI database without installing it."""
import msilib
import sys

source, key = sys.argv[1:]
assert key in {"ProductCode", "ProductVersion", "UpgradeCode"}
db = msilib.OpenDatabase(source, msilib.MSIDBOPEN_READONLY)
view = db.OpenView(f"SELECT `Value` FROM `Property` WHERE `Property` = '{key}'")
view.Execute(None)
record = view.Fetch()
assert record, key
print(record.GetString(1))
view.Close()
