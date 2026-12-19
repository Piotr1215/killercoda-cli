#!/usr/bin/env python3

"""
Step management module for killercoda-cli.
Provides functionality for managing scenario steps, including renaming, addition, and planning.
"""

import os
import re
from typing import List

from killercoda_cli.file_operations import FileOperation

# A path in index.json that belongs to a step: step1.md, or anything in step1/.
STEP_PATH = re.compile(r"(?P<prefix>(?:\./)?)(?P<name>step(?P<number>\d+))(?P<rest>\.md|/.*)")


def get_current_steps_dict(directory_items):
    """
    Map step numbers to file paths.

    Args:
        directory_items: List of directory contents

    Returns:
        dict: {step_number: file_path}

    Raises:
        ValueError: If two items have the same step number, such as step1 and step1.md
    """
    steps_dict = {}
    for item in directory_items:
        if item.startswith("step") and (os.path.isdir(item) or item.endswith(".md")):
            try:
                step_num = int(item.replace("step", "").replace(".md", ""))
            except ValueError:
                continue
            if step_num in steps_dict:
                # Only one of them would be renamed, and the new step would overwrite the other.
                first, second = sorted([steps_dict[step_num], item])
                raise ValueError(
                    f"'{first}' and '{second}' are both step {step_num}. "
                    "Renumber or remove one of them, then try again."
                )
            steps_dict[step_num] = item
    return steps_dict


def get_user_input(steps_dict, step_title_input, step_number_input):
    """
    Process and validate user input for new step.

    Args:
        steps_dict: Current step mapping
        step_title_input: New step title
        step_number_input: Desired step number

    Returns:
        tuple: (step_title, step_number)

    Raises:
        ValueError: If step number invalid
    """
    step_title = step_title_input
    highest_step_num = max(steps_dict.keys(), default=0)
    while True:
        step_number = int(step_number_input)
        if 1 <= step_number <= highest_step_num + 1:
            break
        else:
            raise ValueError(
                f"Invalid step number: {step_number_input}. Please enter a valid step number between 1 and {highest_step_num+1}."
            )
    return step_title, step_number


def plan_renaming(steps_dict, insert_step_num):
    """
    Plan step renaming operations.

    Args:
        steps_dict: Current step mapping
        insert_step_num: New step position

    Returns:
        list: [(old_name, new_name), ...]
    """
    sorted_step_nums = sorted(steps_dict.keys())
    renaming_plan = []
    for step_num in sorted_step_nums:
        if step_num >= insert_step_num:
            renaming_plan.append((steps_dict[step_num], f"step{step_num + 1}"))
    renaming_plan.reverse()
    return renaming_plan


# TODO:(piotr1215) replace os calls with data structure
def calculate_renaming_operations(renaming_plan):
    """
    Generate file operations for renaming.

    Args:
        renaming_plan: List of rename operations

    Returns:
        list: FileOperation instances

    Raises:
        ValueError: If renaming a step's markdown would overwrite another file in its directory
    """
    file_operations = []
    for old_name, new_name in renaming_plan:
        if os.path.isdir(old_name):
            # Rename the directory itself, so that everything in it moves with the step
            file_operations.append(FileOperation("rename", old_name, content=new_name))

            # The markdown file is named after the step too
            old_step_md = f"{old_name}/{old_name}.md"
            if os.path.isfile(old_step_md):
                taken = f"{old_name}/{new_name}.md"
                if os.path.lexists(taken):
                    raise ValueError(
                        f"'{old_step_md}' can't become '{new_name}.md', because '{taken}' exists. "
                        "Rename or remove that file, then try again."
                    )
                file_operations.append(
                    FileOperation(
                        "rename", f"{new_name}/{old_name}.md", content=f"{new_name}/{new_name}.md"
                    )
                )
        else:
            # Handle standalone markdown file
            new_step_md = f"{new_name}.md"
            file_operations.append(
                FileOperation("rename", old_name, content=new_step_md)
            )
    return file_operations


def calculate_new_step_file_operations(
    insert_step_num: int, step_title: str, step_type: str
) -> List[FileOperation]:
    """
    Generate operations for new step creation.

    Args:
        insert_step_num: Step number to insert
        step_title: New step title
        step_type: Step type ('r' or 'v')

    Returns:
        List[FileOperation]: Creation operations
    """
    new_step_folder = f"step{insert_step_num}"
    new_step_md = f"{new_step_folder}/step{insert_step_num}.md"
    file_operations = [
        FileOperation("makedirs", new_step_folder),
        FileOperation("write_file", new_step_md, content=f"# {step_title}\n"),
    ]

    if step_type == "r":
        # Regular step with background/foreground scripts
        new_step_background = f"{new_step_folder}/background.sh"
        new_step_foreground = f"{new_step_folder}/foreground.sh"
        file_operations += [
            FileOperation(
                "write_file",
                new_step_background,
                content=f'#!/bin/sh\necho "{step_title} script"\n',
            ),
            FileOperation(
                "write_file",
                new_step_foreground,
                content=f'#!/bin/sh\necho "{step_title} script"\n',
            ),
            FileOperation("chmod", new_step_background, mode=0o755),
            FileOperation("chmod", new_step_foreground, mode=0o755),
        ]
    elif step_type == "v":
        # Verify step with verify script
        new_step_verify = f"{new_step_folder}/verify.sh"
        file_operations += [
            FileOperation(
                "write_file",
                new_step_verify,
                content=f'#!/bin/sh\necho "{step_title} script"\n',
            ),
            FileOperation("chmod", new_step_verify, mode=0o755),
        ]
    return file_operations


def renumber_step_path(path: str, insert_step_num: int) -> str:
    """
    Update an index.json path the way the renaming plan moves its file.

    Args:
        path: Path from index.json, such as step1/step1.md or step1.md
        insert_step_num: New step position

    Returns:
        str: The path after the insertion, or the same path if its file doesn't move
    """
    match = STEP_PATH.fullmatch(path)
    if not match or int(match["number"]) < insert_step_num:
        return path
    old_name, new_name = match["name"], f"step{int(match['number']) + 1}"
    rest = f"/{new_name}.md" if match["rest"] == f"/{old_name}.md" else match["rest"]
    return f"{match['prefix']}{new_name}{rest}"


def calculate_index_json_updates(insert_step_num, step_title, current_index_data, step_type):
    """
    Update index.json for new step.

    Args:
        insert_step_num: Step number to insert
        step_title: New step title
        current_index_data: Current index.json content
        step_type: Step type ('r' or 'v')

    Returns:
        dict: Updated index.json data
    """
    data = current_index_data
    new_step_data = {
        "title": step_title,
        "text": f"step{insert_step_num}/step{insert_step_num}.md",
    }

    if step_type == "v":
        new_step_data["verify"] = f"step{insert_step_num}/verify.sh"
    else:
        new_step_data["background"] = f"step{insert_step_num}/background.sh"

    # Point the existing steps to where their files move
    for step in data["details"]["steps"]:
        for key in ("text", "background", "foreground", "verify"):
            if isinstance(step.get(key), str):
                step[key] = renumber_step_path(step[key], insert_step_num)

    data["details"]["steps"].insert(insert_step_num - 1, new_step_data)

    return data
