import serial
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from collections import deque
import struct
import threading
import wave
import time
from datetime import datetime

# Configuration
SERIAL_PORT = 'COM11'  # Change to your port (e.g., '/dev/ttyUSB0' on Linux, 'COM3' on Windows)
BAUD_RATE = 115200
SAMPLE_RATE = 16000
WAVEFORM_BUFFER_SIZE = 1000  # Number of samples to display
RECORDING_BUFFER_SIZE = 160000  # ~10 seconds at 16kHz

class AudioVisualizer:
    def __init__(self, port, baudrate):
        self.ser = None
        self.port = port
        self.baudrate = baudrate
        
        # Buffers
        self.waveform_buffer = deque(maxlen=WAVEFORM_BUFFER_SIZE)
        self.recording_buffer = []
        self.is_recording = False
        self.recording_started = False
        
        # Statistics
        self.current_amplitude = 0
        self.peak_amplitude = 0
        
        # Initialize buffers with zeros
        for _ in range(WAVEFORM_BUFFER_SIZE):
            self.waveform_buffer.append(0)
        
        # Setup plot
        self.setup_plot()
        
        # Keyboard listener
        self.setup_keyboard_listener()
        
        # Connect to serial
        self.connect_serial()
        
    def connect_serial(self):
        """Connect to ESP32 serial port"""
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=0.1)
            print(f"Connected to {self.port} at {self.baudrate} baud")
            time.sleep(2)  # Wait for connection to stabilize
        except Exception as e:
            print(f"Error connecting to serial port: {e}")
            print("Please check your port name and try again.")
            exit(1)
    
    def setup_plot(self):
        """Setup matplotlib figure and subplots"""
        self.fig = plt.figure(figsize=(12, 8))
        self.fig.canvas.manager.set_window_title('ESP32 Audio Visualizer')
        
        # Waveform plot
        self.ax1 = plt.subplot(2, 1, 1)
        self.ax1.set_title('Live Audio Waveform', fontsize=14, fontweight='bold')
        self.ax1.set_ylabel('Amplitude')
        self.ax1.set_ylim(-32768, 32768)
        self.ax1.set_xlim(0, WAVEFORM_BUFFER_SIZE)
        self.ax1.grid(True, alpha=0.3)
        self.line, = self.ax1.plot([], [], 'b-', linewidth=1)
        
        # Amplitude bar plot
        self.ax2 = plt.subplot(2, 1, 2)
        self.ax2.set_title('Amplitude Levels', fontsize=14, fontweight='bold')
        self.ax2.set_ylabel('Level')
        self.ax2.set_ylim(0, 15000)
        self.ax2.set_xlim(0, 2)
        self.bars = self.ax2.bar(['RMS', 'Peak'], [0, 0], color=['green', 'red'])
        
        # Status text
        self.status_text = self.fig.text(0.5, 0.95, 'Status: Ready | Press S to start recording, E to stop', 
                                        ha='center', fontsize=12, bbox=dict(boxstyle='round', facecolor='wheat', alpha=0.5))
        
        plt.tight_layout(rect=[0, 0, 1, 0.93])
        
    def setup_keyboard_listener(self):
        """Setup keyboard event listener"""
        self.fig.canvas.mpl_connect('key_press_event', self.on_key_press)
        
    def on_key_press(self, event):
        """Handle keyboard input"""
        if event.key == 's' or event.key == 'S':
            if not self.is_recording:
                self.start_recording()
        elif event.key == 'e' or event.key == 'E':
            if self.is_recording:
                self.stop_recording()
        elif event.key == 'q' or event.key == 'Q':
            print("Quitting...")
            plt.close('all')
            
    def start_recording(self):
        """Start recording audio data"""
        self.is_recording = True
        self.recording_started = True
        self.recording_buffer = []
        self.status_text.set_text('Status: 🔴 RECORDING... | Press E to stop recording')
        self.status_text.set_bbox(dict(boxstyle='round', facecolor='red', alpha=0.7))
        print("Recording started...")
        
    def stop_recording(self):
        """Stop recording and save to WAV file"""
        self.is_recording = False
        self.status_text.set_text('Status: Saving recording... | Press S to start new recording')
        self.status_text.set_bbox(dict(boxstyle='round', facecolor='yellow', alpha=0.7))
        
        if len(self.recording_buffer) > 0:
            # Save in a separate thread to avoid blocking
            threading.Thread(target=self.save_recording, daemon=True).start()
        else:
            print("No data to save!")
            self.status_text.set_text('Status: Ready | Press S to start recording, E to stop')
            self.status_text.set_bbox(dict(boxstyle='round', facecolor='wheat', alpha=0.5))
    
    def save_recording(self):
        """Save recorded audio to WAV file"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"recording_{timestamp}.wav"
        
        try:
            # Convert to 16-bit PCM
            audio_data = np.array(self.recording_buffer, dtype=np.int16)
            
            # Save as WAV file
            with wave.open(filename, 'wb') as wav_file:
                wav_file.setnchannels(1)  # Mono
                wav_file.setsampwidth(2)  # 2 bytes = 16 bits
                wav_file.setframerate(SAMPLE_RATE)
                wav_file.writeframes(audio_data.tobytes())
            
            duration = len(self.recording_buffer) / SAMPLE_RATE
            print(f"Recording saved: {filename} ({duration:.2f} seconds, {len(self.recording_buffer)} samples)")
            
            self.status_text.set_text(f'Status: Saved {filename} | Press S to start new recording')
            self.status_text.set_bbox(dict(boxstyle='round', facecolor='lightgreen', alpha=0.7))
            
            # Reset status after 3 seconds
            time.sleep(3)
            self.status_text.set_text('Status: Ready | Press S to start recording, E to stop')
            self.status_text.set_bbox(dict(boxstyle='round', facecolor='wheat', alpha=0.5))
            
        except Exception as e:
            print(f"Error saving recording: {e}")
            self.status_text.set_text('Status: Error saving file | Press S to try again')
            self.status_text.set_bbox(dict(boxstyle='round', facecolor='red', alpha=0.7))
    
    def parse_serial_data(self):
        """Read and parse data from serial port"""
        try:
            if self.ser and self.ser.in_waiting:
                line = self.ser.readline().decode('utf-8', errors='ignore').strip()
                
                # Parse RMS and Peak values from serial output
                # Expected format: "RMS: 1234, Peak: 5678, Samples: 512"
                if "RMS:" in line and "Peak:" in line:
                    parts = line.split(',')
                    try:
                        rms_str = parts[0].split(':')[1].strip()
                        peak_str = parts[1].split(':')[1].strip()
                        
                        self.current_amplitude = int(rms_str)
                        self.peak_amplitude = int(peak_str)
                        
                        # Add to waveform buffer (using RMS as representative value)
                        self.waveform_buffer.append(self.current_amplitude)
                        
                        # Add to recording buffer if recording
                        if self.is_recording:
                            self.recording_buffer.append(self.current_amplitude)
                            
                    except (ValueError, IndexError):
                        pass
                        
        except Exception as e:
            print(f"Error reading serial data: {e}")
    
    def update_plot(self, frame):
        """Update plot with new data"""
        # Read new data
        self.parse_serial_data()
        
        # Update waveform
        y_data = list(self.waveform_buffer)
        x_data = range(len(y_data))
        self.line.set_data(x_data, y_data)
        
        # Update amplitude bars
        self.bars[0].set_height(self.current_amplitude)
        self.bars[1].set_height(self.peak_amplitude)
        
        # Update bar colors based on level
        if self.current_amplitude > 10000:
            self.bars[0].set_color('red')
        elif self.current_amplitude > 5000:
            self.bars[0].set_color('orange')
        else:
            self.bars[0].set_color('green')
        
        # Update recording status indicator
        if self.is_recording:
            samples_recorded = len(self.recording_buffer)
            duration = samples_recorded / SAMPLE_RATE if samples_recorded > 0 else 0
            self.status_text.set_text(f'Status: 🔴 RECORDING... {duration:.1f}s ({samples_recorded} samples) | Press E to stop')
        
        return self.line, *self.bars
    
    def start(self):
        """Start the visualization"""
        print("\n=== ESP32 Audio Visualizer ===")
        print("Controls:")
        print("  S - Start recording")
        print("  E - Stop recording and save to WAV file")
        print("  Q - Quit")
        print("\nWaiting for data...\n")
        
        # Start animation
        ani = FuncAnimation(self.fig, self.update_plot, interval=50, blit=True, cache_frame_data=False)
        plt.show()
        
        # Cleanup
        if self.ser:
            self.ser.close()
            print("Serial port closed")

if __name__ == "__main__":
    # Create and start visualizer
    try:
        visualizer = AudioVisualizer(SERIAL_PORT, BAUD_RATE)
        visualizer.start()
    except KeyboardInterrupt:
        print("\nProgram interrupted by user")
    except Exception as e:
        print(f"Error: {e}")
        import traceback
        traceback.print_exc()