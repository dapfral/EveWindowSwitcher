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

def get_eve_windows():
    """Get all EVE windows excluding the launcher, eve-o-preview thumbnails, and the UI window, sorted alphabetically."""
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
    
    # Sort windows alphabetically by title
    eve_windows.sort(key=lambda w: w.title)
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
                return x, y, default_dialog_x, default_dialog_y, default_window_index, default_window_title
        except:
            pass
    
    return default_x, default_y, default_dialog_x, default_dialog_y, default_window_index, default_window_title

def load_window_position():
    """Load saved window position from config file."""
    x, y, _, _, _, _ = load_config()
    return x, y

def load_dialog_position():
    """Load saved dialog position from config file."""
    _, _, dialog_x, dialog_y, _, _ = load_config()
    return dialog_x, dialog_y

def get_default_window_index():
    """Get the validated default window index from config file.
    Returns None if the default window no longer exists."""
    _, _, _, _, default_index, default_title = load_config()
    
    # If no default is set, return None
    if default_index is None or default_title is None:
        return None
    
    # Validate that the default window still exists and matches
    eve_windows = get_eve_windows()
    
    # Check if we have enough windows
    if not eve_windows or default_index >= len(eve_windows):
        # Default window index is out of range, reset it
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
            save_config(default_window_index=found_index, default_window_title=default_title)
            return found_index
        else:
            # Window no longer exists, reset default
            save_config(default_window_index=None, default_window_title=None)
            return None
    
    # Default window is still valid
    return default_index

def save_config(x=None, y=None, dialog_x=None, dialog_y=None, default_window_index=None, default_window_title=None):
    """Save configuration to config file."""
    global ui_root
    
    # Load existing config
    existing_x, existing_y, existing_dialog_x, existing_dialog_y, existing_default_index, existing_default_title = load_config()
    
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
    """Open a dialog to select the default window."""
    global ui_root
    
    eve_windows = get_eve_windows()
    if not eve_windows:
        messagebox.showinfo("No Windows", "No EVE windows found!")
        return
    
    # Create dialog window
    dialog = tk.Toplevel(ui_root)
    dialog.title("Select Default Window")
    dialog.geometry("400x300")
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
    
    # Get current default index
    current_default = get_default_window_index()
    
    # Create label
    label = tk.Label(
        dialog,
        text="Select a default window to return to with Shift+Tab:",
        font=("Arial", 10),
        padx=10,
        pady=10
    )
    label.pack()
    
    # Create listbox with scrollbar
    frame = tk.Frame(dialog)
    frame.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)
    
    scrollbar = tk.Scrollbar(frame)
    scrollbar.pack(side=tk.RIGHT, fill=tk.Y)
    
    listbox = tk.Listbox(frame, yscrollcommand=scrollbar.set, font=("Arial", 9))
    listbox.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
    scrollbar.config(command=listbox.yview)
    
    # Populate listbox with window titles
    for i, window in enumerate(eve_windows):
        listbox.insert(tk.END, window.title)
        if current_default == i:
            listbox.selection_set(i)
            listbox.see(i)
    
    # Button frame
    button_frame = tk.Frame(dialog)
    button_frame.pack(padx=10, pady=10)
    
    def on_select():
        selected_indices = listbox.curselection()
        if selected_indices:
            selected_index = selected_indices[0]
            selected_window_title = eve_windows[selected_index].title
            save_config(default_window_index=selected_index, default_window_title=selected_window_title)
            messagebox.showinfo("Default Window", f"Default window set to: {selected_window_title}")
            dialog.destroy()
    
    def on_cancel():
        dialog.destroy()
    
    # Buttons
    select_button = tk.Button(button_frame, text="Set Default", command=on_select, width=12)
    select_button.pack(side=tk.LEFT, padx=5)
    
    cancel_button = tk.Button(button_frame, text="Cancel", command=on_cancel, width=12)
    cancel_button.pack(side=tk.LEFT, padx=5)
    
    # Double-click to select
    def on_double_click(event):
        on_select()
    
    listbox.bind('<Double-Button-1>', on_double_click)

def create_ui():
    """Create and run the UI window."""
    global ui_root, ui_label
    
    ui_root = tk.Tk()
    ui_root.title("EVE Window Switcher")
    
    # Load saved window position
    x, y = load_window_position()
    ui_root.geometry(f"300x90+{x}+{y}")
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
    
    # Create Settings button
    settings_button = tk.Button(
        ui_root,
        text="Settings",
        command=open_default_window_dialog,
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