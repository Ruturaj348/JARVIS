with open('src/jarvis_frontend/activation.py', 'r') as f:
    lines = f.readlines()

# Find class ActivationComponent
class_start = None
for i, line in enumerate(lines):
    if 'class ActivationComponent:' in line:
        class_start = i
        break

if class_start == -1:
    print("Class not found")
    exit(1)

# Find the end of the class (before module-level functions)
# The class should end before 'resident_state' function
class_end = None
for i in range(class_start + 1, len(lines)):
    line = lines[i].rstrip()
    # Module-level function/class definitions start at indent 0
    if line.strip() and not line.startswith(' ') and not line.startswith('\t'):
        if 'def ' in line or 'class ' in line:
            if i > class_start + 10:  # Not the class definition itself
                class_end = i
                break

if class_end is None:
    class_end = len(lines)

print(f'Class starts at line {class_start + 1}, ends at line {class_end}')

# Indent all lines in the class body (between class_start+1 and class_end)
# that are not already indented
for i in range(class_start + 1, class_end):
    line = lines[i]
    if line.strip() and not line.startswith(' ') and not line.startswith('\t'):
        # This line should be indented but isn't
        lines[i] = '    ' + line
        print(f'Indented line {i+1}: {lines[i].rstrip()}')

with open('src/jarvis_frontend/activation.py', 'w') as f:
    f.writelines(lines)

print('Fixed class indentation')