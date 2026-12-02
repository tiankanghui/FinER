import copy


FORMAT_INSTRUCTION = '''FINAL OUTPUT PROTOCOL REMINDER
This reminder changes only output formatting, not the financial question or its evidence.
Return one JSON object with exactly two keys, "answer" and "program". Both values must be strings. Do not use Markdown fences, a reasoning section, an array, or any text outside the object.
The program must follow the original task's sequential-program grammar, not Python or a nested mathematical expression. Every operation is one separate op(argument1, argument2) step. Separate complete steps with comma and space. Write only the operations allowed by the original instructions.
Never nest an operation inside an argument. Introduce a separate earlier step instead. #0 means the result of the first completed step; #1 means the second. The first step cannot use #0 or any other result reference. Never refer to a current or future step, a previous conversation turn, or an undefined variable through # references.
For the supported table aggregates, use the exact source row label as the first argument and the literal lower-case none as the second. Do not replace an exact row label with a year or nest a table operation inside an arithmetic operation.
Use the original instructions for units, constants, percentages and precision. Do not turn a displayed percentage into an integer operand when the original evaluator expects a fraction. Use only supplied report numbers as evidence.
Synthetic syntax example, not evidence for the current question: {"answer":"0.5","program":"subtract(30, 20), divide(#0, 20)"}.
Synthetic syntax example for separate steps: {"answer":"2","program":"add(15, 5), divide(#0, 10)"}. Do not copy these example numbers into the current answer.
Only when the original task explicitly allows a number-selection program may program be a single numeric literal. Otherwise output a supported sequential program.
For a conversation, answer the current question using the supplied report and the actual prior turns. A previous assistant answer may be wrong. Program result references are local to this response, not to prior turns.
Deliver the answer and program directly in the required JSON object. No tools or additional model calls are available.'''


def format_messages(original):
    messages = copy.deepcopy(original)
    if not messages or messages[0].get('role') != 'system' or not isinstance(messages[0].get('content'), str):
        raise ValueError('Expected the original financial task system instruction')
    messages[0]['content'] += '\n\n' + FORMAT_INSTRUCTION
    return messages


def solve(observation, sdk):
    response = sdk.model(format_messages(observation['messages']), max_tokens=32768)
    return response['content']
