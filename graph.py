import os
from typing import TypedDict
from dotenv import load_dotenv
from pydantic import BaseModel, Field
from langchain_groq import ChatGroq
from langgraph.graph import StateGraph, START, END

from validator import validate_sales_data
from sandbox import run_in_sandbox

load_dotenv()


# 1) Structured output schema for Groq
class RepairPlan(BaseModel):
    diagnosis: str = Field(description="Short root-cause explanation of why the CSV failed validation")
    python_code: str = Field(
        description="Complete, standalone Python script using pandas that reads the broken CSV and writes clean.csv"
    )
    risk_warning: bool = Field(
        description="True if fixing the data requires dropping rows or guessing missing critical values"
    )


# 2) Shared LangGraph state
class PipelineState(TypedDict):
    work_dir: str
    current_file: str
    is_valid: bool
    validation_report: str
    sandbox_error: str
    diagnosis: str
    generated_code: str
    attempts: int


# 3) LLM setup (Groq + structured output)
llm = ChatGroq(model="openai/gpt-oss-120b", temperature=0)
structured_llm = llm.with_structured_output(RepairPlan)


# 4) Node 1: Validate the current CSV with Pandera
def validate_node(state: PipelineState) -> dict:
    file_path = os.path.join(state["work_dir"], state["current_file"])
    is_valid, report = validate_sales_data(file_path)

    print(f"\n[VALIDATE] File: {state['current_file']} | Valid: {is_valid}")
    if not is_valid:
        print(f"[VALIDATE] Errors:\n{report}")

    return {
        "is_valid": is_valid,
        "validation_report": report,
    }


# 5) Node 2: Ask Groq for a Pandas repair script
def generate_fix_node(state: PipelineState) -> dict:
    file_path = os.path.join(state["work_dir"], state["current_file"])
    with open(file_path, "r", encoding="utf-8") as f:
        sample_lines = "".join([f.readline() for _ in range(6)])

    attempt_num = state["attempts"] + 1
    print(f"\n[FIX GENERATOR] Attempt {attempt_num}/3 - Asking Groq for a repair script...")

    prompt = f"""You are an expert Python & Pandas Data Engineer.
Fix the broken CSV file '{state["current_file"]}' so it strictly passes this target schema:
- order_id (int, not null, unique)
- customer_id (int, not null)
- customer_email (str, not null, valid email matching [^@]+@[^@]+\\.[^@]+)
- amount (float, not null, >= 0)
- No extra columns allowed!

Current CSV sample (first lines):
{sample_lines}

Pandera validation error report:
{state["validation_report"]}

Previous Docker sandbox execution error (if any):
{state["sandbox_error"] or "None"}

Write a complete, standalone Python script using pandas that:
1. Reads '{state["current_file"]}' from the current working directory.
2. Fixes all schema, naming, formatting, and value issues (strip currency symbols, rename columns, drop or fix invalid rows if necessary).
3. Saves the repaired DataFrame to 'clean.csv' with index=False.
Return ONLY valid Python code in the python_code field (no markdown fences).
"""
    plan: RepairPlan = structured_llm.invoke(prompt)
    print(f"[FIX GENERATOR] Diagnosis: {plan.diagnosis}")

    return {
        "diagnosis": plan.diagnosis,
        "generated_code": plan.python_code,
        "attempts": attempt_num,
        "sandbox_error": "",
    }


# 6) Node 3: Execute the generated script inside Docker
def execute_sandbox_node(state: PipelineState) -> dict:
    script_name = "fix_script.py"
    script_path = os.path.join(state["work_dir"], script_name)

    with open(script_path, "w", encoding="utf-8") as f:
        f.write(state["generated_code"])

    print(f"\n[SANDBOX] Running {script_name} inside Docker...")
    success, output = run_in_sandbox(state["work_dir"], script_name)
    print(f"[SANDBOX OUTPUT]\n{output.strip()}")

    if success:
        clean_path = os.path.join(state["work_dir"], "clean.csv")
        if os.path.exists(clean_path):
            print("[SANDBOX] clean.csv created! Moving to re-validate.")
            return {
                "sandbox_error": "",
                "current_file": "clean.csv",
            }
        else:
            msg = "Script ran with exit code 0, but 'clean.csv' was NOT created!"
            print(f"[SANDBOX] {msg}")
            return {
                "sandbox_error": msg,
            }
    else:
        print("[SANDBOX] Script crashed!")
        return {
            "sandbox_error": output,
        }


# 7) Conditional routing functions
def route_after_validation(state: PipelineState) -> str:
    if state["is_valid"]:
        print("\n[ROUTER] File is VALID! Ending pipeline.")
        return END
    if state["attempts"] >= 3:
        print("\n[ROUTER] Max attempts (3) reached. Stopping pipeline.")
        return END
    return "generate_fix"


def route_after_sandbox(state: PipelineState) -> str:
    if state["sandbox_error"]:
        if state["attempts"] >= 3:
            print("\n[ROUTER] Sandbox failed on final attempt. Stopping.")
            return END
        return "generate_fix"
    return "validate"


# 8) Build and compile the LangGraph state machine
builder = StateGraph(PipelineState)

builder.add_node("validate", validate_node)
builder.add_node("generate_fix", generate_fix_node)
builder.add_node("execute_sandbox", execute_sandbox_node)

builder.add_edge(START, "validate")

builder.add_conditional_edges(
    "validate",
    route_after_validation,
    {
        "generate_fix": "generate_fix",
        END: END,
    },
)

builder.add_edge("generate_fix", "execute_sandbox")

builder.add_conditional_edges(
    "execute_sandbox",
    route_after_sandbox,
    {
        "generate_fix": "generate_fix",
        "validate": "validate",
        END: END,
    },
)

app = builder.compile()


# 9) Local test run
if __name__ == "__main__":
    initial_state: PipelineState = {
        "work_dir": "test_run",
        "current_file": "broken_sales.csv",
        "is_valid": False,
        "validation_report": "",
        "sandbox_error": "",
        "diagnosis": "",
        "generated_code": "",
        "attempts": 0,
    }

    final_state = app.invoke(initial_state)

    print("\n================ FINAL RESULT ================")
    print("Is Valid:", final_state["is_valid"])
    print("Attempts:", final_state["attempts"])
    print("Final File:", final_state["current_file"])
    print("Diagnosis:", final_state["diagnosis"])
    print("==============================================")