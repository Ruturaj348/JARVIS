import ast

code = """
class ActivationComponent:
    def _hide_sidebar(self) -> bool:
        \"\"\"Test\"\"\"
        pass
"""

try:
    ast.parse(code)
    print('Isolated method OK')
except SyntaxError as e:
    print(f'Error: {e}')