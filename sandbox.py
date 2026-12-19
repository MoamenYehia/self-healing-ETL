import os 
import docker 
from docker.errors import DockerException , ContainerError
from streamlit import container

def run_in_sandbox(work_dir:str , script_name:str)->tuple[bool , str]:

    client = docker.from_env()

    abs_work_dir = os.path.abspath(work_dir)

    container=None

    try:
        container= client.containers.run(
            image="etl-sandbox:latest",
            command=f"python {script_name}",
            volumes={abs_work_dir: {"bind": "/workspace", "mode": "rw"}},
            network_mode="none",
            mem_limit="256m",
            remove=False,
            detach=True
        )
        result = container.wait()
        exit_code= result.get("StatusCode", -1)

        output = container.logs(stdout=True, stderr=True).decode("utf-8")
        return (exit_code == 0), output
    
    finally:
        if container:
            try:
                container.remove(force=True)
            except DockerException as e:
                print(f"Warning: Failed to remove container: {e}")

# --- Quick Local Test ---
if __name__ == "__main__":  
    os.makedirs("test_run", exist_ok=True)

    # Test 1: Valid script
    with open("test_run/good_script.py", "w") as f:
        f.write("import pandas as pd\nprint('Success! Pandas:', pd.__version__)\n")

    print("Test 1 (Valid):", run_in_sandbox("test_run", "good_script.py"))

    # Test 2: Broken script (simulating bad LLM code)
    with open("test_run/bad_script.py", "w") as f:
        f.write("import pandas as pd\ndf = pd.read_csv('missing_file.csv')\n")

    print("Test 2 (Broken):", run_in_sandbox("test_run", "bad_script.py"))