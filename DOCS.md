## How do we debug LLM as a judge:

We run a single task with harbor and tell harbor not to delete the container to make sure we can debug it later:

Note: 

```
Harbor 0.14.0’s local Docker backend treats delete=false as “don’t delete images/volumes aggressively”, not
  “keep the container”. 

When delete=False, harbor still runs:

  docker compose down

  docker compose down removes the container. With delete=True, Harbor runs the stronger cleanup:

  docker compose down --rmi local --volumes --remove-orphans

  To actually retain the container, pass the Docker environment kwarg:

  harbor run -p tasks/2_conc_diff_sys_traj -a codex -m gpt-5.5 \
    --ae CODEX_FORCE_AUTH_JSON=1 \
    --no-delete \
    --ek keep_containers=true

  That makes Harbor call docker compose stop instead of down, so the container should remain visible under docker ps -a
```


```
harbor run -p tasks/2_conc_diff_sys_traj -a codex -m gpt-5.5 \
    --ae CODEX_FORCE_AUTH_JSON=1 \
    --no-delete \
    --ek keep_containers=true
```

Then we do a 

```
docker ps -a
```

Which gives container ID

We then use container ID to start container with:

```
docker start CONTAINER_ID
```

Then set anthropic key inside the container with:

```
export ANTHROPIC_API_KEY=’sk-ant…’
```

You can get this from ~/.zshrc in absolut

Then we go to root:

```
cd /
```

and do 

```
uvx --from 'harbor-rewardkit==0.1.*' rewardkit /tests
```

This runs the rewardkit from the tests folder. Then says output at /logs/verifier

You can check the time on saving. It might be 1 Hr behind in BST cause the time is in UTC or something inside the container idk

## Workflow to add a new task

#### Step 1: Create your task
Now that Harbor is installed, run the following command to create a new task directory with the required files:


harbor task init TASKNAME
This will generate a task directory with the following structure:


TASKNAME/
├── instruction.md         # Task instructions
├── task.toml              # Configuration and metadata
├── environment/
│   └── Dockerfile         # Container definition
├── solution/
│   └── solve.sh           # Solution script
└── tests/
    │── test_outputs.py    # Pytest unit tests
    └── test.sh            # Test verification script

#### Step 2: Write the task instructions

Complete these two files:

TASKNAME/instruction.md
TASKNAME/task.toml

#### Step 3: Create the task environment

Edit the docker file in the environment/ directory that was generated:

TASKNAME/environment/Dockerfile

#### Step 4: Test your solution idea

harbor task start-env -p TASKNAME -e docker -a -i # or use daytona or modal

Inside the container, test a solution to your problem. Make sure solution works without requiring interactive input:


#### Step 5: Write the solution script
Take the command you verified in the previous step and create the solution script. This file will be used by the Oracle agent to ensure the task is solvable.

Update the solution/solve.sh file

#### Step 6: Create the test script
The test script verifies whether the agent successfully completed the task. It must produce a reward file in /logs/verifier/. This tutorial uses pytest for simplicity, but for multi-criterion verifiers, weighted scoring, or LLM-as-a-judge rubrics, consider using Reward Kit instead.

Update the tests/test.sh file:


#### Step 7: Test your task with the Oracle agent
Run the following command to verify your task is solved by the solution script:


harbor run -p TASKNAME -a oracle
If successful, you should see output indicating the task was completed and the reward was 1.

Troubleshooting

If the Oracle agent fails, check:

The solution script has execute permissions
The Dockerfile installs all required dependencies
The test script correctly writes to /logs/verifier/reward.txt
The paths in your tests match the paths in your solution

#### Step 8 (Optional): Test with a real agent
Test your task with an actual AI agent to see if it can solve the task. For example, using Terminus with Claude:


harbor run \
  -p TASKNAME \
  -a terminus-2 \
  -m anthropic/claude-haiku-4-5
Step 10 (Optional): Inspect the output in the viewer
Launch the viewer to browse the run's trajectory, verifier logs, and artifacts:


harbor view ./jobs
Open the latest job, pick the TASKNAME trial, and check the Verifier Logs tab to see your pytest output and the final reward. The Trajectory tab walks you through each step the agent took — invaluable when debugging why a real agent fails the task.

#### Step 9: Contribute your task!

Congratulations! You've created your first Harbor task. Your task is now ready to be used for benchmarking AI agents!


## How to write tests

Each task should have two folders: One with checks for correctness these are deterministic and one with LLM as judge rubrics that test the process these are LLM powered and are non deterministic. 