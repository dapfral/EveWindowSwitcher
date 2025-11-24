import keyboard
import pygetwindow as gw
import win32gui
import win32con
import win32process
import win32api
import pyautogui
import time
import sys
import ctypes
import os
import tkinter as tk
from tkinter import messagebox
from threading import Thread
import json

# Required for the SetForegroundWindow permissions fix
user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# Global variable to track the current window index
current_window_index = 0

# Global variables for UI
ui_root = None
ui_label = None
update_template_dropdown_callback = None

# Configuration file path for saving window position
CONFIG_FILE = os.path.join(os.path.dirname(__file__), "eve_window_switcher_config.json")

def force_foreground_window(hwnd):
    """Force a window to the foreground using Alt+Tab-like behavior"""
    try:
        # Method 1: Use AllowSetForegroundWindow to bypass restrictions
        try:
            # Get our own process ID
            own_pid = os.getpid()
            # Allow ourselves to set foreground window
            user32.AllowSetForegroundWindow(own_pid)
        except:
            pass
        
        # Make sure window is visible and not minimized
        try:
            if win32gui.IsIconic(hwnd):
                win32gui.ShowWindow(hwnd, win32con.SW_RESTORE)
            win32gui.ShowWindow(hwnd, win32con.SW_SHOW)
        except:
            pass
        
        # Get the current foreground window
        current_hwnd = user32.GetForegroundWindow()
        
        # Get thread IDs
        try:
            current_thread = win32process.GetWindowThreadProcessId(current_hwnd)[0]
            target_thread = win32process.GetWindowThreadProcessId(hwnd)[0]
            
            # Only attach if threads are different
            if current_thread != target_thread:
                # Attach to target thread's input
                user32.AttachThreadInput(current_thread, target_thread, True)
                
                # Now set foreground
                try:
                    win32gui.SetForegroundWindow(hwnd)
                    win32gui.BringWindowToTop(hwnd)
                    user32.SetActiveWindow(hwnd)
                except:
                    pass
                
                # Detach
                user32.AttachThreadInput(current_thread, target_thread, False)
            else:
                # Same thread, just set foreground
                try:
                    win32gui.SetForegroundWindow(hwnd)
                    win32gui.BringWindowToTop(hwnd)
                    user32.SetActiveWindow(hwnd)
                except:
                    pass
        except:
            # Fallback: just try to set foreground
            try:
                win32gui.SetForegroundWindow(hwnd)
                win32gui.BringWindowToTop(hwnd)
            except:
                pass
        
        # Method 2: Simulate Alt+Tab if direct methods fail
        # Check if window is now in foreground
        time.sleep(0.02)
        if user32.GetForegroundWindow() != hwnd:
            # Window didn't get focus, try Alt+Tab simulation
            try:
                # Send Alt down
                win32api.keybd_event(0x12, 0, 0, 0)  # VK_MENU (Alt)
                time.sleep(0.01)
                
                # Find window in Alt+Tab list and switch to it
                win32gui.SetForegroundWindow(hwnd)
                
                # Release Alt
                time.sleep(0.01)
                win32api.keybd_event(0x12, 0, 2, 0)  # VK_MENU release
            except:
                pass
        
        # Wait and verify the window received focus
        for attempt in range(15):
            try:
                if user32.GetForegroundWindow() == hwnd:
                    # Success! Wait a bit longer to ensure it's fully active
                    time.sleep(0.1)
                    return True
            except:
                pass
            
            # Not focused yet, try again
            time.sleep(0.02)
            try:
                win32gui.SetForegroundWindow(hwnd)
                win32gui.BringWindowToTop(hwnd)
            except:
                pass
        
        # Even if verification failed, consider it a success
        # (the window might be focused but GetForegroundWindow is unreliable)
        return True
        
    except Exception as e:
        # Silently handle any errors - we don't want to spam error messages
        # The window switching will still work in most cases even if some operations fail
        return False

def get_all_eve_windows_raw():
    """Get all EVE windows (raw list) excluding only launcher, eve-o-preview thumbnails, and UI window.
    Does not apply ordering or filtering. Used for settings dialog."""
    global ui_root
    eve_windows = []
    ui_hwnd = None
    if ui_root:
        try:
            ui_hwnd = ui_root.winfo_id()
        except:
            pass
    
    for w in gw.getAllWindows():
        if "EVE" in w.title and "Launcher" not in w.title:
            # Filter out the UI window
            if "Window Switcher" in w.title:
                continue
            
            try:
                # Get the window handle
                hwnd = w._hWnd
                
                # Also check if this is the UI window by comparing handles
                if ui_hwnd and hwnd == ui_hwnd:
                    continue
                
                # Get the process ID and process name
                _, pid = win32process.GetWindowThreadProcessId(hwnd)
                handle = win32api.OpenProcess(win32con.PROCESS_QUERY_INFORMATION | win32con.PROCESS_VM_READ, False, pid)
                process_name = win32process.GetModuleFileNameEx(handle, 0)
                win32api.CloseHandle(handle)
                
                # Extract just the executable name
                exe_name = os.path.basename(process_name).lower()
                
                # Filter out eve-o-preview windows (thumbnails)
                # eve-o-preview thumbnails will be from the eve-o-preview process
                if "eve-o-preview" in exe_name or "eveopreview" in exe_name:
                    continue
                
                # Include all other EVE windows (they should be from the real EVE executable)
                eve_windows.append(w)
            except Exception as e:
                # If we can't get process info, check title to avoid including UI window
                if "Window Switcher" not in w.title:
                    eve_windows.append(w)
    
    return eve_windows

def get_eve_windows():
    """Get all EVE windows excluding the launcher, eve-o-preview thumbnails, and the UI window.
    Uses template order if active, then custom order, otherwise sorts alphabetically.
    Filters out omitted windows for tab cycling."""
    eve_windows = get_all_eve_windows_raw()
    
    # Try to use template order first
    active_template = load_active_template()
    order_to_use = None
    omitted_windows = None
    
    if active_template:
        templates = load_templates()
        if templates and active_template in templates:
            template = templates[active_template]
            order_to_use = template.get('window_order')
            omitted_windows = template.get('omitted_windows', [])
    
    # If no template order, try custom order
    if not order_to_use:
        order_to_use = load_custom_window_order()
    
    if order_to_use:
        # Create a mapping of title to window
        title_to_window = {w.title: w for w in eve_windows}
        
        # Build ordered list based on order
        ordered_windows = []
        used_titles = set()
        
        # First, add windows in order (excluding omitted ones)
        for title in order_to_use:
            if title in title_to_window:
                # Skip if this window is omitted
                if omitted_windows and title in omitted_windows:
                    continue
                ordered_windows.append(title_to_window[title])
                used_titles.add(title)
        
        # Then, add any new windows that weren't in the order (alphabetically, excluding omitted)
        new_windows = [w for w in eve_windows if w.title not in used_titles]
        new_windows.sort(key=lambda w: w.title)
        # Filter out omitted windows from new windows too
        if omitted_windows:
            new_windows = [w for w in new_windows if w.title not in omitted_windows]
        ordered_windows.extend(new_windows)
        
        return ordered_windows
    else:
        # Sort windows alphabetically by title
        eve_windows.sort(key=lambda w: w.title)
        # Filter out omitted windows if template is active
        if omitted_windows:
            eve_windows = [w for w in eve_windows if w.title not in omitted_windows]
        return eve_windows

def update_ui_window_name(window_name):
    """Update the UI label with the current window name."""
    global ui_label
    if ui_label:
        ui_label.config(text=f"Current: {window_name}")

def switch_to_window(index):
    """Switch to the window at the specified index in the EVE windows list."""
    global current_window_index
    
    eve_windows = get_eve_windows()
    
    # Check if we have enough windows
    if not eve_windows:
        print("No EVE game windows found!")
        update_ui_window_name("No windows found")
        return
    
    if index >= len(eve_windows):
        print(f"Only {len(eve_windows)} EVE game windows found, can't switch to index {index}")
        return
    
    # Update current window index
    current_window_index = index
    
    # Get target window
    target_window = eve_windows[index]
    
    try:
        # Get the hwnd (window handle)
        hwnd = target_window._hWnd
        
        # Use our enhanced function to force focus
        # This function now handles all errors internally
        force_foreground_window(hwnd)
        print(f"Switched to window: {target_window.title}")
        update_ui_window_name(target_window.title)
    except Exception as e:
        # Only print errors for unexpected issues, not SetForegroundWindow failures
        # which are handled internally by force_foreground_window
        error_str = str(e)
        if "SetForegroundWindow" not in error_str:
            print(f"Error switching to window: {error_str}")
        # Still update UI even if there was an error
        try:
            update_ui_window_name(target_window.title)
        except:
            pass

def cycle_forward():
    """Cycle to the next EVE window."""
    global current_window_index
    
    eve_windows = get_eve_windows()
    if not eve_windows:
        print("No EVE game windows found!")
        return
        
    # Move to next window, wrap around if at the end
    next_index = (current_window_index + 1) % len(eve_windows)
    switch_to_window(next_index)

def go_to_first():
    """Switch to the default EVE window, or first window if no default is set."""
    default_index = get_default_window_index()
    if default_index is not None:
        switch_to_window(default_index)
    else:
        switch_to_window(0)

def load_config():
    """Load saved configuration from config file."""
    default_x = 100
    default_y = 100
    default_dialog_x = None
    default_dialog_y = None
    default_window_index = None
    default_window_title = None
    custom_window_order = None
    templates = None
    active_template = None
    
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, 'r') as f:
                config = json.load(f)
                x = config.get('x', default_x)
                y = config.get('y', default_y)
                default_dialog_x = config.get('dialog_x', None)
                default_dialog_y = config.get('dialog_y', None)
                default_window_index = config.get('default_window_index', None)
                default_window_title = config.get('default_window_title', None)
                custom_window_order = config.get('custom_window_order', None)
                templates = config.get('templates', None)
                active_template = config.get('active_template', None)
                return x, y, default_dialog_x, default_dialog_y, default_window_index, default_window_title, custom_window_order, templates, active_template
        except:
            pass
    
    return default_x, default_y, default_dialog_x, default_dialog_y, default_window_index, default_window_title, custom_window_order, templates, active_template

def load_window_position():
    """Load saved window position from config file."""
    x, y, _, _, _, _, _, _, _ = load_config()
    return x, y

def load_dialog_position():
    """Load saved dialog position from config file."""
    _, _, dialog_x, dialog_y, _, _, _, _, _ = load_config()
    return dialog_x, dialog_y

def load_custom_window_order():
    """Load custom window order from config file."""
    _, _, _, _, _, _, custom_order, _, _ = load_config()
    return custom_order

def load_templates():
    """Load templates from config file."""
    _, _, _, _, _, _, _, templates, _ = load_config()
    return templates if templates else {}

def load_active_template():
    """Load active template name from config file."""
    _, _, _, _, _, _, _, _, active_template = load_config()
    return active_template

def save_template(template_name, window_order, default_window_index=None, default_window_title=None, omitted_windows=None):
    """Save a template with the given name."""
    templates = load_templates()
    if templates is None:
        templates = {}
    
    templates[template_name] = {
        'window_order': window_order,
        'default_window_index': default_window_index,
        'default_window_title': default_window_title,
        'omitted_windows': omitted_windows if omitted_windows else []
    }
    
    save_config(templates=templates)

def delete_template(template_name):
    """Delete a template by name."""
    templates = load_templates()
    if templates and template_name in templates:
        del templates[template_name]
        save_config(templates=templates)
        
        # If this was the active template, clear it
        active_template = load_active_template()
        if active_template == template_name:
            save_config(active_template=None)

def get_default_window_index():
    """Get the validated default window index from config file.
    Returns None if the default window no longer exists."""
    _, _, _, _, default_index, default_title, _, _, _ = load_config()
    
    # Check if we're using a template
    active_template = load_active_template()
    if active_template:
        templates = load_templates()
        if templates and active_template in templates:
            template = templates[active_template]
            template_default_index = template.get('default_window_index')
            template_default_title = template.get('default_window_title')
            if template_default_index is not None and template_default_title is not None:
                default_index = template_default_index
                default_title = template_default_title
    
    # If no default is set, return None
    if default_index is None or default_title is None:
        return None
    
    # Validate that the default window still exists and matches
    eve_windows = get_eve_windows()
    
    # Check if we have enough windows
    if not eve_windows or default_index >= len(eve_windows):
        # Default window index is out of range, reset it
        if not active_template:
            save_config(default_window_index=None, default_window_title=None)
        return None
    
    # Check if the window at that index still has the same title
    if eve_windows[default_index].title != default_title:
        # Window title changed, try to find it by title
        found_index = None
        for i, window in enumerate(eve_windows):
            if window.title == default_title:
                found_index = i
                break
        
        if found_index is not None:
            # Found the window at a different index, update it
            if not active_template:
                save_config(default_window_index=found_index, default_window_title=default_title)
            return found_index
        else:
            # Window no longer exists, reset default
            if not active_template:
                save_config(default_window_index=None, default_window_title=None)
            return None
    
    # Default window is still valid
    return default_index

def save_config(x=None, y=None, dialog_x=None, dialog_y=None, default_window_index=None, default_window_title=None, custom_window_order=None, templates=None, active_template=None):
    """Save configuration to config file."""
    global ui_root
    
    # Load existing config
    existing_x, existing_y, existing_dialog_x, existing_dialog_y, existing_default_index, existing_default_title, existing_custom_order, existing_templates, existing_active_template = load_config()
    
    # Use provided values or keep existing ones
    if x is None:
        if ui_root:
            try:
                geometry = ui_root.geometry()
                parts = geometry.split('+')
                if len(parts) == 3:
                    x = int(parts[1])
                    y = int(parts[2])
                else:
                    x, y = existing_x, existing_y
            except:
                x, y = existing_x, existing_y
        else:
            x, y = existing_x, existing_y
    
    if dialog_x is None:
        dialog_x = existing_dialog_x
    if dialog_y is None:
        dialog_y = existing_dialog_y
    
    if default_window_index is None:
        default_window_index = existing_default_index
    if default_window_title is None:
        default_window_title = existing_default_title
    
    if custom_window_order is None:
        custom_window_order = existing_custom_order
    
    if templates is None:
        templates = existing_templates
    
    if active_template is None:
        active_template = existing_active_template
    
    config = {
        'x': x,
        'y': y
    }
    
    if dialog_x is not None and dialog_y is not None:
        config['dialog_x'] = dialog_x
        config['dialog_y'] = dialog_y
    
    if default_window_index is not None and default_window_title is not None:
        config['default_window_index'] = default_window_index
        config['default_window_title'] = default_window_title
    
    if custom_window_order is not None:
        config['custom_window_order'] = custom_window_order
    
    if templates is not None:
        config['templates'] = templates
    
    if active_template is not None:
        config['active_template'] = active_template
    
    try:
        with open(CONFIG_FILE, 'w') as f:
            json.dump(config, f)
    except Exception as e:
        print(f"Error saving config: {str(e)}")

def save_dialog_position(dialog_x, dialog_y):
    """Save dialog window position to config file."""
    save_config(dialog_x=dialog_x, dialog_y=dialog_y)

def save_window_position():
    """Save current window position to config file."""
    save_config()

def exit_program():
    print("Exiting program...")
    # os._exit(0) will terminate everything including the UI thread
    # No need to manually clean up UI since it's in a daemon thread
    os._exit(0)

def open_default_window_dialog():
    """Open a dialog to select the default window and reorder windows."""
    global ui_root
    
    # Get all windows (not filtered) for display in settings
    all_eve_windows = get_all_eve_windows_raw()
    if not all_eve_windows:
        messagebox.showinfo("No Windows", "No EVE windows found!")
        return
    
    # Create dialog window
    dialog = tk.Toplevel(ui_root)
    dialog.title("Settings - Window Order & Default")
    dialog.geometry("500x500")
    dialog.resizable(True, True)
    dialog.attributes('-topmost', True)
    dialog.transient(ui_root)
    dialog.grab_set()
    
    # Load saved dialog position or center on parent window
    dialog.update_idletasks()
    saved_x, saved_y = load_dialog_position()
    if saved_x is not None and saved_y is not None:
        dialog.geometry(f"+{saved_x}+{saved_y}")
    else:
        # Center the dialog on the parent window
        x = ui_root.winfo_x() + (ui_root.winfo_width() // 2) - (dialog.winfo_width() // 2)
        y = ui_root.winfo_y() + (ui_root.winfo_height() // 2) - (dialog.winfo_height() // 2)
        dialog.geometry(f"+{x}+{y}")
    
    # Save dialog position when moved (debounced to avoid excessive saves)
    last_saved_pos = (dialog.winfo_x(), dialog.winfo_y())
    save_timer = None
    
    def on_dialog_configure(event=None):
        nonlocal last_saved_pos, save_timer
        if event and event.widget == dialog:
            # Get current position
            current_x = dialog.winfo_x()
            current_y = dialog.winfo_y()
            
            # Only save if position actually changed
            if (current_x, current_y) != last_saved_pos:
                # Cancel previous timer if exists
                if save_timer:
                    dialog.after_cancel(save_timer)
                
                # Schedule save after a short delay (debounce)
                # Capture current position in closure
                save_x, save_y = current_x, current_y
                def delayed_save():
                    nonlocal last_saved_pos
                    save_dialog_position(save_x, save_y)
                    last_saved_pos = (save_x, save_y)
                
                save_timer = dialog.after(500, delayed_save)  # Save 500ms after movement stops
    
    # Bind to window movement events
    dialog.bind('<Configure>', on_dialog_configure)
    
    # Template selector frame at the top
    template_select_frame = tk.Frame(dialog)
    template_select_frame.pack(padx=10, pady=5, fill=tk.X)
    
    tk.Label(template_select_frame, text="Active Profile:", font=("Arial", 9)).pack(side=tk.LEFT, padx=5)
    
    template_select_var = tk.StringVar()
    template_select_dropdown = tk.OptionMenu(template_select_frame, template_select_var, "None")
    template_select_dropdown.config(font=("Arial", 9), width=20)
    template_select_dropdown.pack(side=tk.LEFT, padx=5)
    
    def update_template_select_dropdown():
        """Update the template dropdown in settings dialog."""
        templates = load_templates()
        menu = template_select_dropdown['menu']
        menu.delete(0, tk.END)
        
        # Add "None" option
        menu.add_command(label="None", command=lambda: on_template_select_changed("None"))
        
        # Add template options
        if templates:
            for template_name in sorted(templates.keys()):
                menu.add_command(label=template_name, command=lambda name=template_name: on_template_select_changed(name))
        
        # Set current selection
        active_template = load_active_template()
        if active_template:
            template_select_var.set(active_template)
        else:
            template_select_var.set("None")
    
    def on_template_select_changed(template_name):
        """Handle template selection change in settings dialog."""
        template_select_var.set(template_name)
        
        # Use nonlocal to modify variables in outer scope
        nonlocal window_titles, omitted_windows, active_template, display_to_title
        
        if template_name == "None":
            # Clear active template
            save_config(active_template=None)
            save_config(custom_window_order=None)
            active_template = None
            omitted_windows = set()
        else:
            # Set active template
            save_config(active_template=template_name)
            active_template = template_name
            
            # Load template data
            templates = load_templates()
            if templates and template_name in templates:
                template = templates[template_name]
                window_order = template.get('window_order')
                omitted_windows = set(template.get('omitted_windows', []))
                if window_order:
                    save_config(custom_window_order=window_order)
        
        # Reload all windows (not filtered) for display
        current_all_windows = get_all_eve_windows_raw()
        
        # Get window order
        current_window_order = None
        if active_template:
            templates = load_templates()
            if templates and active_template in templates:
                template = templates[active_template]
                current_window_order = template.get('window_order')
        
        if not current_window_order:
            current_window_order = load_custom_window_order()
        
        # Build ordered list of all windows (including omitted ones)
        if current_window_order:
            title_to_window = {w.title: w for w in current_all_windows}
            ordered_all_windows = []
            used_titles = set()
            
            for title in current_window_order:
                if title in title_to_window:
                    ordered_all_windows.append(title_to_window[title])
                    used_titles.add(title)
            
            new_windows = [w for w in current_all_windows if w.title not in used_titles]
            new_windows.sort(key=lambda w: w.title)
            ordered_all_windows.extend(new_windows)
        else:
            ordered_all_windows = sorted(current_all_windows, key=lambda w: w.title)
        
        # Rebuild window_titles list
        window_titles = [w.title for w in ordered_all_windows]
        
        # Refresh display to update indicators
        refresh_listbox_display()
        
        # Update main window dropdown if callback exists
        global update_template_dropdown_callback
        if update_template_dropdown_callback:
            update_template_dropdown_callback()
        
        # Reset current window index since order may have changed
        global current_window_index
        current_window_index = 0
    
    # Initialize template dropdown
    update_template_select_dropdown()
    
    # Get current default index
    current_default = get_default_window_index()
    
    # Create instruction label
    instruction_label = tk.Label(
        dialog,
        text="Drag and drop to reorder. Right-click to toggle include/exclude from tab order. Double-click to set as default:",
        font=("Arial", 9),
        padx=10,
        pady=5,
        wraplength=480
    )
    instruction_label.pack()
    
    # Get omitted windows from active template if any
    active_template = load_active_template()
    omitted_windows = set()
    window_order = None
    if active_template:
        templates = load_templates()
        if templates and active_template in templates:
            template = templates[active_template]
            omitted_windows = set(template.get('omitted_windows', []))
            window_order = template.get('window_order')
    
    # If no template order, try custom order
    if not window_order:
        window_order = load_custom_window_order()
    
    # Build ordered list of all windows (including omitted ones) for display
    if window_order:
        # Create mapping of title to window
        title_to_window = {w.title: w for w in all_eve_windows}
        ordered_all_windows = []
        used_titles = set()
        
        # Add windows in order (including omitted ones for display)
        for title in window_order:
            if title in title_to_window:
                ordered_all_windows.append(title_to_window[title])
                used_titles.add(title)
        
        # Add any new windows that weren't in the order (alphabetically)
        new_windows = [w for w in all_eve_windows if w.title not in used_titles]
        new_windows.sort(key=lambda w: w.title)
        ordered_all_windows.extend(new_windows)
    else:
        # Sort all windows alphabetically
        ordered_all_windows = sorted(all_eve_windows, key=lambda w: w.title)
    
    # Create listbox with scrollbar
    frame = tk.Frame(dialog)
    frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    
    scrollbar = tk.Scrollbar(frame)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
    listbox = tk.Listbox(frame, yscrollcommand=scrollbar.set, font=("Arial", 9), selectmode=tk.SINGLE)
    listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.config(command=listbox.yview)
    
    # Populate listbox with window titles (all windows, including omitted ones)
    window_titles = [w.title for w in ordered_all_windows]
    display_to_title = {}
    filtered_windows = get_eve_windows()  # Get filtered list for default index
    
    def refresh_listbox_display():
        """Refresh the listbox to update default and omitted indicators."""
        # Get current default
        current_default = get_default_window_index()
        filtered_windows = get_eve_windows()
        
        # Clear and rebuild listbox
        listbox.delete(0, tk.END)
        display_to_title.clear()
        
        for i, title in enumerate(window_titles):
            # Build display title with indicators
            display_title = title
            
            # Add omitted indicator
            if title in omitted_windows:
                display_title = f"✗ {display_title}"
            
            # Add default indicator (★ for default)
            if filtered_windows:
                try:
                    default_idx = next(j for j, w in enumerate(filtered_windows) if w.title == title)
                    if current_default == default_idx:
                        display_title = f"★ {display_title}"
                except (StopIteration, ValueError):
                    pass
            
            listbox.insert(tk.END, display_title)
            display_to_title[display_title] = title
            
            # Select default window if found
            if filtered_windows:
                try:
                    default_idx = next(j for j, w in enumerate(filtered_windows) if w.title == title)
                    if current_default == default_idx:
                        listbox.selection_set(i)
                        listbox.see(i)
                except (StopIteration, ValueError):
                    pass
    
    # Initial population
    refresh_listbox_display()
    
    # Drag and drop variables
    drag_start_index = None
    drag_item = None
    
    def on_button_press(event):
        """Handle mouse button press for drag start."""
        nonlocal drag_start_index, drag_item
        if event.widget != listbox:
            return
        
        # Get the item under the cursor
        index = listbox.nearest(event.y)
        if index >= 0:
            drag_start_index = index
            drag_item = listbox.get(index)
            # Select the item being dragged
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(index)
    
    def on_button_motion(event):
        """Handle mouse motion during drag."""
        nonlocal drag_start_index
        if drag_start_index is None or event.widget != listbox:
            return
        
        # Get the item under the cursor
        index = listbox.nearest(event.y)
        if index >= 0 and index != drag_start_index:
            # Highlight the drop position
            listbox.selection_clear(0, tk.END)
            listbox.selection_set(index)
    
    def on_button_release(event):
        """Handle mouse button release for drag end."""
        nonlocal drag_start_index, drag_item
        if drag_start_index is None or event.widget != listbox:
            return
        
        # Get the drop index
        drop_index = listbox.nearest(event.y)
        
        if drop_index >= 0 and drop_index != drag_start_index and drag_item:
            # Get actual title (remove all indicators)
            actual_title = display_to_title.get(drag_item, drag_item.lstrip("★ ").lstrip("✗ ").strip())
            
            # Remove item from original position in window_titles
            if actual_title in window_titles:
                old_index = window_titles.index(actual_title)
                window_titles.pop(old_index)
                
                # Adjust drop index if we're moving forward (deleting shifts indices left)
                if drop_index > drag_start_index:
                    # Item was deleted before drop position, so indices shifted left by 1
                    final_index = drop_index - 1
                else:
                    # Item was deleted after drop position, no adjustment needed
                    final_index = drop_index
            else:
                final_index = drop_index
            
            # Insert the moved item at the correct position in window_titles
            if final_index < len(window_titles):
                window_titles.insert(final_index, actual_title)
            else:
                window_titles.append(actual_title)
            
            # Save the new order
            save_config(custom_window_order=window_titles.copy())
            
            # Refresh display to update indicators and show correct order
            refresh_listbox_display()
            
            # Update selection to the moved item
            if final_index < listbox.size():
                listbox.selection_set(final_index)
                listbox.see(final_index)
        
        # Reset drag variables
        drag_start_index = None
        drag_item = None
    
    # Right-click context menu to toggle include/exclude
    def toggle_include_exclude(event):
        """Toggle include/exclude status of selected window."""
        selection = listbox.curselection()
        if not selection:
            return
        
        index = selection[0]
        display_title = listbox.get(index)
        # Remove all indicators to get actual title
        actual_title = display_title.lstrip("★ ").lstrip("✗ ").strip()
        actual_title = display_to_title.get(display_title, actual_title)
        
        # Toggle omitted status
        if actual_title in omitted_windows:
            omitted_windows.discard(actual_title)
        else:
            omitted_windows.add(actual_title)
        
        # Refresh display to update indicators
        refresh_listbox_display()
        
        # Reselect the item
        if index < listbox.size():
            listbox.selection_set(index)
        
        # Update window_titles to reflect current order
        window_titles.clear()
        for i in range(listbox.size()):
            display = listbox.get(i)
            actual = display_to_title.get(display, display.lstrip("★ ").lstrip("✗ ").strip())
            window_titles.append(actual)
    
    # Bind drag and drop events
    listbox.bind('<Button-1>', on_button_press)
    listbox.bind('<B1-Motion>', on_button_motion)
    listbox.bind('<ButtonRelease-1>', on_button_release)
    listbox.bind('<Button-3>', toggle_include_exclude)  # Right-click to toggle
    
    # Template save frame
    template_frame = tk.Frame(dialog)
    template_frame.pack(padx=10, pady=5)
    
    tk.Label(template_frame, text="Save as Template:", font=("Arial", 9)).pack(side=tk.LEFT, padx=5)
    template_entry = tk.Entry(template_frame, font=("Arial", 9), width=20)
    template_entry.pack(side=tk.LEFT, padx=5)
    
    def on_save_template():
        """Save current order as a template."""
        template_name = template_entry.get().strip()
        if not template_name:
            messagebox.showwarning("No Name", "Please enter a template name.")
            return
        
        # Get current order (actual titles, not display titles)
        current_order = []
        for i in range(listbox.size()):
            display = listbox.get(i)
            actual = display_to_title.get(display, display.lstrip("✗ "))
            current_order.append(actual)
        
        # Get current default
        current_default = get_default_window_index()
        default_title = None
        if current_default is not None:
            current_eve_windows = get_eve_windows()
            if current_eve_windows and current_default < len(current_eve_windows):
                default_title = current_eve_windows[current_default].title
        
        # Get omitted windows list
        omitted_list = list(omitted_windows)
        
        # Save template
        save_template(template_name, current_order, current_default, default_title, omitted_list)
        messagebox.showinfo("Template Saved", f"Template '{template_name}' saved successfully!")
        template_entry.delete(0, tk.END)
        
        # Refresh template dropdowns
        update_template_select_dropdown()
        global update_template_dropdown_callback
        if update_template_dropdown_callback:
            update_template_dropdown_callback()
    
    save_template_button = tk.Button(template_frame, text="Save", command=on_save_template, width=8)
    save_template_button.pack(side=tk.LEFT, padx=5)
    
    # Button frame
    button_frame = tk.Frame(dialog)
    button_frame.pack(padx=10, pady=10)
    
    def on_set_default():
        """Set the selected window as default."""
        selected_indices = listbox.curselection()
        if selected_indices:
            selected_index = selected_indices[0]
            # Get actual title from display title (remove all indicators)
            display_title = listbox.get(selected_index)
            selected_window_title = display_to_title.get(display_title, display_title.lstrip("★ ").lstrip("✗ ").strip())
            
            # Find the index in the filtered window list (for tab cycling)
            filtered_windows = get_eve_windows()
            default_index = None
            for i, window in enumerate(filtered_windows):
                if window.title == selected_window_title:
                    default_index = i
                    break
            
            if default_index is None:
                # Window is omitted, can't set as default
                messagebox.showwarning("Cannot Set Default", f"Window '{selected_window_title}' is omitted from tab cycle and cannot be set as default.")
                return
            
            # Save default window
            if active_template:
                # Save to template
                templates = load_templates()
                if templates and active_template in templates:
                    templates[active_template]['default_window_index'] = default_index
                    templates[active_template]['default_window_title'] = selected_window_title
                    save_config(templates=templates)
            else:
                # Save to global config
                save_config(default_window_index=default_index, default_window_title=selected_window_title)
            
            # Update display to show default indicator
            refresh_listbox_display()
            messagebox.showinfo("Default Window", f"Default window set to: {selected_window_title}")
        else:
            messagebox.showwarning("No Selection", "Please select a window first.")
    
    def on_save_and_close():
        """Save order and close dialog."""
        # Save the current order (actual titles, not display titles)
        current_order = []
        for i in range(listbox.size()):
            display = listbox.get(i)
            # Remove all indicators to get actual title
            actual = display_to_title.get(display, display.lstrip("★ ").lstrip("✗ ").strip())
            current_order.append(actual)
        save_config(custom_window_order=current_order)
        
        # If active template, update its omitted windows
        if active_template:
            templates = load_templates()
            if templates and active_template in templates:
                templates[active_template]['omitted_windows'] = list(omitted_windows)
                save_config(templates=templates)
        
        # Refresh template dropdown
        global update_template_dropdown_callback
        if update_template_dropdown_callback:
            update_template_dropdown_callback()
        
        dialog.destroy()
    
    def on_cancel():
        """Close dialog without saving order changes."""
        dialog.destroy()
    
    # Buttons
    set_default_button = tk.Button(button_frame, text="Set Default", command=on_set_default, width=12)
    set_default_button.pack(side=tk.LEFT, padx=5)
    
    save_button = tk.Button(button_frame, text="Save & Close", command=on_save_and_close, width=12)
    save_button.pack(side=tk.LEFT, padx=5)
    
    cancel_button = tk.Button(button_frame, text="Cancel", command=on_cancel, width=12)
    cancel_button.pack(side=tk.LEFT, padx=5)
    
    # Double-click to set as default
    def on_double_click(event):
        # Only set default if not right-clicking (which toggles include/exclude)
        if event.num == 1:  # Left button double-click
            on_set_default()
    
    listbox.bind('<Double-Button-1>', on_double_click)

def create_ui():
    """Create and run the UI window."""
    global ui_root, ui_label, update_template_dropdown_callback
    
    ui_root = tk.Tk()
    ui_root.title("EVE Window Switcher")
    
    # Load saved window position
    x, y = load_window_position()
    ui_root.geometry(f"300x130+{x}+{y}")
    ui_root.resizable(False, False)
    
    # Ensure window is fully initialized before setting topmost
    ui_root.update_idletasks()
    
    # Make window always on top
    ui_root.attributes('-topmost', True)
    ui_root.lift()  # Bring window to front
    
    # Save window position when moved (debounced to avoid excessive saves)
    last_saved_pos = (x, y)
    save_timer = None
    
    def on_window_configure(event=None):
        nonlocal last_saved_pos, save_timer
        if event and event.widget == ui_root:
            # Get current position
            current_x = ui_root.winfo_x()
            current_y = ui_root.winfo_y()
            
            # Only save if position actually changed
            if (current_x, current_y) != last_saved_pos:
                # Cancel previous timer if exists
                if save_timer:
                    ui_root.after_cancel(save_timer)
                
                # Schedule save after a short delay (debounce)
                # Capture current position in closure
                save_x, save_y = current_x, current_y
                def delayed_save():
                    nonlocal last_saved_pos
                    save_window_position()
                    last_saved_pos = (save_x, save_y)
                
                save_timer = ui_root.after(500, delayed_save)  # Save 500ms after movement stops
    
    # Bind to window movement events
    ui_root.bind('<Configure>', on_window_configure)
    
    # Exit program when UI window is closed
    def on_closing():
        save_window_position()  # Save position before closing
        exit_program()
    
    ui_root.protocol("WM_DELETE_WINDOW", on_closing)
    
    # Create label to show current window
    ui_label = tk.Label(
        ui_root,
        text="Current: No window selected",
        font=("Arial", 10),
        padx=10,
        pady=5
    )
    ui_label.pack(expand=True)
    
    # Template selector frame
    template_frame = tk.Frame(ui_root)
    template_frame.pack(pady=2)
    
    tk.Label(template_frame, text="Profile:", font=("Arial", 9)).pack(side=tk.LEFT, padx=5)
    
    template_var = tk.StringVar()
    template_dropdown = tk.OptionMenu(template_frame, template_var, "None")
    template_dropdown.config(font=("Arial", 9), width=15)
    template_dropdown.pack(side=tk.LEFT, padx=5)
    
    def update_template_dropdown():
        """Update the template dropdown with available templates."""
        templates = load_templates()
        menu = template_dropdown['menu']
        menu.delete(0, tk.END)
        
        # Add "None" option
        menu.add_command(label="None", command=lambda: on_template_selected("None"))
        
        # Add template options
        if templates:
            for template_name in sorted(templates.keys()):
                menu.add_command(label=template_name, command=lambda name=template_name: on_template_selected(name))
        
        # Set current selection
        active_template = load_active_template()
        if active_template:
            template_var.set(active_template)
        else:
            template_var.set("None")
    
    # Store callback globally so settings dialog can refresh dropdown
    update_template_dropdown_callback = update_template_dropdown
    
    def on_template_selected(template_name):
        """Handle template selection."""
        template_var.set(template_name)
        
        if template_name == "None":
            # Clear active template
            save_config(active_template=None)
            # Reset to custom order or alphabetical
            save_config(custom_window_order=None)
        else:
            # Set active template
            save_config(active_template=template_name)
            
            # Load template order
            templates = load_templates()
            if templates and template_name in templates:
                template = templates[template_name]
                window_order = template.get('window_order')
                if window_order:
                    save_config(custom_window_order=window_order)
        
        # Reset current window index since order may have changed
        global current_window_index
        current_window_index = 0
    
    # Initialize template dropdown
    update_template_dropdown()
    
    # Create Settings button
    settings_button = tk.Button(
        ui_root,
        text="Settings",
        command=lambda: [open_default_window_dialog(), update_template_dropdown()],
        font=("Arial", 9),
        width=12
    )
    settings_button.pack(pady=5)
    
    # Update UI periodically to show current window
    def update_current_window():
        global current_window_index
        try:
            eve_windows = get_eve_windows()
            if eve_windows and current_window_index < len(eve_windows):
                current_window = eve_windows[current_window_index]
                update_ui_window_name(current_window.title)
            else:
                update_ui_window_name("No windows found")
        except:
            pass
        ui_root.after(500, update_current_window)  # Update every 500ms
    
    # Start periodic updates
    update_current_window()
    
    # Run UI mainloop in this thread
    ui_root.mainloop()

def main():
    print("EVE Online Window Switcher")
    print("Press Tab to cycle forward through EVE windows (alphabetically sorted)")
    print("Press Shift+Tab to go to the first EVE window")
    print("Press Shift+Esc to exit")
    
    # Start UI in a separate thread
    ui_thread = Thread(target=create_ui, daemon=True)
    ui_thread.start()
    
    # Give UI time to initialize
    time.sleep(0.5)
    
    # Setup Tab for cycling forward
    keyboard.add_hotkey('tab', cycle_forward)
    
    # Setup Shift+Tab to go to first window
    keyboard.add_hotkey('shift+tab', go_to_first)
    
    # Setup Shift+Esc key to exit (changed from Esc)
    keyboard.add_hotkey('shift+esc', exit_program)
    
    # Keep the script running
    try:
        print("Script running. Press Shift+Esc in terminal to exit.")
        while True:
            time.sleep(0.1)
    except KeyboardInterrupt:
        exit_program()
    
if __name__ == "__main__":
    main()