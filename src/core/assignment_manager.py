import functools
import re
import threading
from datetime import datetime
from .data_handler import DataHandler # Assuming DataHandler is in the same directory

def _synchronized(method):
    """Serializes changes: the GUI and the assistant's (possibly parallel) tool calls can modify data concurrently."""
    @functools.wraps(method)
    def wrapper(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapper


class AssignmentManager:
    """Manages CRUD operations for assignments."""
    # Fields an edit can set even if the record (from an older or hand-edited file) doesn't have them yet
    EDITABLE_FIELDS = {'name', 'class', 'due_date', 'priority', 'difficulty', 'completed'}

    def __init__(self, data_handler: DataHandler):
        """
        Initializes the AssignmentManager.

        Args:
            data_handler: An instance of DataHandler to load/save assignments.
        """
        self.data_handler = data_handler
        self._lock = threading.RLock()
        self.assignments = self.data_handler.load_assignments()
        self._last_id = self._calculate_last_id()
        for assignment in self.assignments:
            if assignment.get('id') in (None, ""):  # Every tab finds assignments by ID
                assignment['id'] = self._generate_id()
            # A hand-edited file can have these as null or leave out the name. Without a null field, every tab uses its default
            for field in ('class', 'priority', 'difficulty', 'completed'):
                if field in assignment and assignment[field] is None:
                    del assignment[field]
            assignment.setdefault('name', "Untitled assignment")

    def _calculate_last_id(self):
        """Calculates the last used ID from loaded assignments."""
        # IDs are compared as text, so "1" counts too: a new ID must not match it
        return max((int(a['id']) for a in self.assignments if re.fullmatch(r"[0-9]{1,4000}", str(a.get('id')))), default=0)

    def _generate_id(self):
        """Generates a new unique ID for an assignment."""
        self._last_id += 1
        return self._last_id

    def get_assignments(self):
        """Returns the current list of all assignments."""
        return self.assignments

    @_synchronized
    def add_assignment(self, assignment_data: dict):
        """
        Adds a new assignment to the list and saves it.

        Args:
            assignment_data: A dictionary containing the new assignment's details.
                             Expected keys: 'name', 'class', 'due_date' (datetime object),
                             'priority', 'difficulty', 'completed' (optional).

        Returns:
            tuple: (bool_success, message_or_new_id)
                   (True, new_assignment_id) on success.
                   (False, error_message_string) on failure.
        """
        name = assignment_data.get('name')
        subject_class = assignment_data.get('class') # 'class' is a reserved keyword, using subject_class internally
        due_date = assignment_data.get('due_date') # Expected to be a datetime object
        priority = assignment_data.get('priority')
        difficulty = assignment_data.get('difficulty')
        completed = assignment_data.get('completed', False)

        # Basic validation
        if not all([name, subject_class, due_date, priority, difficulty is not None]):
            return False, "Error: Name, class, due date, priority, and difficulty are required."
        
        if not isinstance(due_date, datetime):
            return False, f"Error: Due date must be a datetime object, got {type(due_date)}."

        try:
            difficulty_val = int(difficulty)
            if not (1 <= difficulty_val <= 10):
                return False, "Error: Difficulty must be an integer between 1 and 10."
        except ValueError:
            return False, "Error: Difficulty must be a valid integer."

        new_id = self._generate_id()
        new_assignment = {
            'id': new_id, 
            'name': str(name),
            'class': str(subject_class),
            'due_date': due_date, # Already a datetime object
            'priority': str(priority), 
            'difficulty': difficulty_val,
            'completed': bool(completed),
            'date_added': datetime.now() 
        }
        self.assignments.append(new_assignment)
        if self.data_handler.save_assignments(self.assignments):
            return True, new_id
        else:
            # Attempt to roll back if save failed (though this is rare for file-based save)
            self.assignments.pop() 
            self._last_id -=1 # Decrement ID if save failed
            return False, "Error: Failed to save assignments after adding."

    @_synchronized
    def update_assignment(self, updated_data: dict):
        """
        Updates an existing assignment identified by 'id' in updated_data.

        Args:
            updated_data: A dictionary containing the assignment 'id' and fields to update.

        Returns:
            tuple: (bool_success, message_string)
        """
        assignment_id = updated_data.get('id')
        if assignment_id is None:
            return False, "Error: Assignment ID is required for an update."

        assignment_to_update = self.get_assignment_by_id(assignment_id)
        if not assignment_to_update:
            return False, f"Error: Assignment with ID '{assignment_id}' not found."

        # Validate every field before changing anything, so a bad field can't leave the edit half-applied
        changes = {}
        for key, value in updated_data.items():
            if key == 'id': # Do not update ID
                continue
            if key == 'details': # Ignore details if present in data from older versions
                continue
            if key == 'due_date':
                if isinstance(value, str): # Attempt to parse if string
                    try:
                        value = datetime.strptime(value, '%Y-%m-%d %H:%M:%S')
                    except ValueError:
                        return False, f"Error: Invalid date format for due_date: {value}."
                elif not isinstance(value, datetime):
                    return False, f"Error: Invalid type for due_date: {type(value)}."
            elif key == 'difficulty':
                try:
                    value = int(value)
                except (TypeError, ValueError):
                    return False, "Error: Invalid difficulty value."
                if not (1 <= value <= 10):
                    return False, "Error: Difficulty must be between 1 and 10."
            elif key not in self.EDITABLE_FIELDS and key not in assignment_to_update:
                continue
            changes[key] = value

        # Save a copy with the changes; the live record only changes once that save succeeds
        updated = {**assignment_to_update, **changes}
        if not self.data_handler.save_assignments(
                [updated if a is assignment_to_update else a for a in self.assignments]):
            return False, "Error: Failed to save assignments after update."
        assignment_to_update.update(updated)
        return True, "Assignment updated successfully."

    @_synchronized
    def delete_assignment(self, assignment_id):
        """
        Deletes an assignment by its ID.

        Args:
            assignment_id: The ID of the assignment to delete.

        Returns:
            tuple: (bool_success, message_string)
        """
        assignment_to_delete = self.get_assignment_by_id(assignment_id)
        if assignment_to_delete:
            self.assignments.remove(assignment_to_delete)
            if self.data_handler.save_assignments(self.assignments):
                return True, "Assignment deleted successfully."
            else:
                self.assignments.append(assignment_to_delete) # Rollback remove if save fails
                return False, "Error: Failed to save assignments after deletion."
        return False, f"Error: Assignment with ID '{assignment_id}' not found for deletion."

    @_synchronized
    def delete_if_unchanged(self, copies):
        """
        Deletes the assignments these copies were made from, unless any of them has changed since.
        Checking and deleting happen under one lock, so an edit can't slip in between and be lost.

        Returns:
            tuple: (changed, names of the deleted assignments)
        """
        current = [self.get_assignment_by_id(copy['id']) for copy in copies]
        if any(now and now != copy for now, copy in zip(current, copies)):
            return True, []
        return False, [copy['name'] for copy in copies if self.delete_assignment(copy['id'])[0]]

    @_synchronized
    def toggle_completion(self, assignment_id):
        """
        Toggles the 'completed' status of an assignment by its ID.

        Args:
            assignment_id: The ID of the assignment to toggle.

        Returns:
            tuple: (bool_success, message_string)
        """
        assignment_to_toggle = self.get_assignment_by_id(assignment_id)
        if assignment_to_toggle:
            assignment_to_toggle['completed'] = not assignment_to_toggle.get('completed', False)
            if self.data_handler.save_assignments(self.assignments):
                return True, "Completion status toggled successfully."
            else:
                # Rollback toggle if save fails
                assignment_to_toggle['completed'] = not assignment_to_toggle['completed']
                return False, "Error: Failed to save assignments after toggling completion."
        return False, f"Error: Assignment with ID '{assignment_id}' not found for toggling completion."

    @_synchronized
    def set_completion(self, assignment_id, completed):
        """
        Sets the 'completed' status of an assignment to an explicit value.

        Returns:
            tuple: (bool_success, message_string)
        """
        assignment = self.get_assignment_by_id(assignment_id)
        if not assignment:
            return False, f"Error: Assignment with ID '{assignment_id}' not found."
        if bool(assignment.get('completed', False)) == bool(completed):
            return True, "Completion status unchanged."
        return self.toggle_completion(assignment_id)

    def get_assignment_by_id(self, assignment_id):
        """Retrieves an assignment by its ID."""
        for assignment in self.assignments:
            # Ensure consistent type comparison for ID, e.g. if ID can be int or str
            if str(assignment.get('id')) == str(assignment_id):
                return assignment
        return None
