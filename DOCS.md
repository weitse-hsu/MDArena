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
│   ├── Dockerfile         # Container definition
│   └── inputs/            # Files copied into /app/inputs/
├── solution/               # Optional reference solution
│   └── solve.sh
└── tests/
    ├── test.sh             # Verifier entry point, invokes Reward Kit
    ├── correctness/
    │   ├── checks.py       # Reward Kit criteria (deterministic)
    │   ├── helpers/        # Optional task-local check utilities
    │   └── expected_outputs/  # Optional reference files for checks.py
    └── process/
        └── judge.toml      # LLM-as-judge rubric (non-deterministic)

This is the layout every current task in `tasks/` actually follows — `harbor
task init` may scaffold something simpler (e.g. a single `tests/test_outputs.py`),
so adapt its output to match this structure rather than using it as-is.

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
The test script verifies whether the agent successfully completed the task. Every
task in this repo uses Reward Kit (not raw pytest) so that correctness checks
(`tests/correctness/checks.py`) and LLM-as-judge rubrics (`tests/process/judge.toml`)
share the same verifier plumbing — see "How to write tests" below.

Update the tests/test.sh file:


#### Step 7: Test your task with the Oracle agent
Run the following command to verify your task is solved by the solution script:


harbor run -p TASKNAME -a oracle
If successful, you should see output indicating the task was completed and the reward was 1.

Troubleshooting

If the Oracle agent fails, check:

The solution script has execute permissions
The Dockerfile installs all required dependencies
The test script correctly writes to /logs/verifier/reward.json and /logs/verifier/reward-details.json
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

Each task has two `tests/` subfolders, matching the two ways an output can be judged:

- `tests/correctness/` - deterministic checks. `checks.py` uses Reward Kit
  built-ins (`rk.file_exists`, `rk.file_contains_regex`, `rk.command_succeeds`,
  etc.) or a custom `@criterion` function when no built-in fits. Put reference
  files it needs under `expected_outputs/`, and task-local helper code under
  `helpers/`.
- `tests/process/` - LLM-as-judge rubric. `judge.toml` lists the judge model,
  the files it should inspect, and a set of `[[criterion]]` entries (`binary`
  or `likert`) with a description and weight. Use this for things that can't
  be checked deterministically, e.g. whether the agent's stated reasoning is
  scientifically sound.

`tests/test.sh` invokes Reward Kit against both, which writes the combined
result to `/logs/verifier/reward.json` and `/logs/verifier/reward-details.json`.

Before opening a PR, also run `python scripts/validate_tasks.py` — it checks
that a task's files, `task.toml`, and cross-references between
`instruction.md`/`judge.toml`/`checks.py` are structurally consistent (it does
not run the verifier or grade anything). See [CONTRIBUTING.md](CONTRIBUTING.md)
for details. 