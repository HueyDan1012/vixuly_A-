import serial
import serial.tools.list_ports
import numpy as np
import matplotlib.pyplot as plt
from matplotlib.animation import FuncAnimation
from collections import deque
import wave
import time
from datetime import datetime
import struct
import sys

# Configuration
SERIAL_PORT = 'COM11'  # Change to your port
BAUD_RATE = 115200
SAMPLE_RATE = 16000
WAVEFORM_BUFFER_SIZE = 2000
CHUNK_SIZE = 512  # Process samples in chunks for better performance

class AudioVisualizer:
    def __init__(self, port, baudrate):
        self.ser = None
        self.port = port
        self.baudrate = baudrate
        
        # Buffers
        self.waveform_buffer = deque(maxlen=WAVEFORM_BUFFER_SIZE)
        self.recording_buffer = []
        self.is_recording = False
        self.byte_buffer = bytearray()
        
        # Statistics
        self.current_amplitude = 0
        self.peak_amplitude = 0
        self.samples_received = 0
        self.start_time = time.time()
        self.last_update_time = time.time()
        
        # Performance tracking
        self.frame_count = 0
        self.fps = 0
        
        # Initialize waveform buffer
        self.waveform_buffer.extend([0] * WAVEFORM_BUFFER_SIZE)
        
        # Connect to serial
        self.connect_serial()
        
        # Setup plot
        self.setup_plot()
        
    def connect_serial(self):
        """Connect to ESP32 serial port with better error handling"""
        print("\n" + "="*60)
        print("       ESP32 Audio Visualizer & Recorder")
        print("="*60)
        
        try:
            self.ser = serial.Serial(self.port, self.baudrate, timeout=0.01)
            print(f"\n✅ Connected to {self.port} at {self.baudrate} baud")
            
            # Wait for stable connection
            time.sleep(2)
            self.ser.reset_input_buffer()
            
            # Wait for ESP32 ready signal
            print("⏳ Waiting for ESP32 stream...")
            timeout = time.time() + 5
            
            while time.time() < timeout:
                if self.ser.in_waiting > 0:
                    print("✅ Audio stream detected!")
                    break
                time.sleep(0.1)
            else:
                print("⚠️  No data detected yet, but continuing...")
            
        except serial.SerialException as e:
            print(f"\n❌ Error connecting to serial port: {e}")
            print("\n📋 Available ports:")
            ports = serial.tools.list_ports.comports()
            if ports:
                for p in ports:
                    print(f"   • {p.device}: {p.description}")
            else:
                print("   No serial ports found!")
            sys.exit(1)
    
    def setup_plot(self):
        """Setup matplotlib visualization"""
        plt.style.use('dark_background')
        self.fig = plt.figure(figsize=(15, 9))
        self.fig.canvas.manager.set_window_title('ESP32 Audio Visualizer')
        
        # Create grid layout
        gs = self.fig.add_gridspec(3, 2, height_ratios=[3, 1, 1], hspace=0.3, wspace=0.3)
        
        # Waveform plot (spans both columns)
        self.ax_wave = self.fig.add_subplot(gs[0, :])
        self.ax_wave.set_title('🎵 Live Audio Waveform', fontsize=14, fontweight='bold', pad=10)
        self.ax_wave.set_ylabel('Amplitude')
        self.ax_wave.set_ylim(-32768, 32768)
        self.ax_wave.set_xlim(0, WAVEFORM_BUFFER_SIZE)
        self.ax_wave.grid(True, alpha=0.2, linestyle='--')
        self.ax_wave.axhline(y=0, color='yellow', linestyle='-', linewidth=0.5, alpha=0.3)
        self.line_wave, = self.ax_wave.plot([], [], color='cyan', linewidth=1.2, alpha=0.9)
        
        # Amplitude bars
        self.ax_amp = self.fig.add_subplot(gs[1, 0])
        self.ax_amp.set_title('📊 Amplitude Levels', fontsize=12, fontweight='bold')
        self.ax_amp.set_ylabel('Level')
        self.ax_amp.set_ylim(0, 32768)
        self.ax_amp.set_xlim(-0.5, 1.5)
        self.bars = self.ax_amp.bar(['RMS', 'Peak'], [0, 0], 
                                     color=['#00ff00', '#ff6b6b'], 
                                     width=0.5, alpha=0.8)
        self.bar_labels = [
            self.ax_amp.text(0, 0, '0', ha='center', va='bottom', fontweight='bold', color='white'),
            self.ax_amp.text(1, 0, '0', ha='center', va='bottom', fontweight='bold', color='white')
        ]
        
        # VU Meter style display
        self.ax_vu = self.fig.add_subplot(gs[1, 1])
        self.ax_vu.set_title('🎚️  VU Meter', fontsize=12, fontweight='bold')
        self.ax_vu.set_xlim(0, 100)
        self.ax_vu.set_ylim(0, 1)
        self.ax_vu.axis('off')
        
        # VU meter bar
        self.vu_bar = self.ax_vu.barh([0.5], [0], height=0.3, color='green', alpha=0.8)
        self.vu_text = self.ax_vu.text(50, 0.5, '0%', ha='center', va='center', 
                                       fontsize=16, fontweight='bold', color='white')
        
        # Add threshold lines to VU meter
        self.ax_vu.axvline(x=50, color='yellow', linestyle='--', alpha=0.5, linewidth=1)
        self.ax_vu.axvline(x=80, color='red', linestyle='--', alpha=0.5, linewidth=1)
        
        # Statistics panel
        self.ax_stats = self.fig.add_subplot(gs[2, :])
        self.ax_stats.axis('off')
        
        # Status and info text
        self.status_text = self.fig.text(
            0.5, 0.96, 
            '⚪ Ready | Press [R] to Record | [E] to Stop | [Q] to Quit', 
            ha='center', fontsize=11, 
            bbox=dict(boxstyle='round,pad=0.8', facecolor='#2c3e50', alpha=0.9, edgecolor='cyan')
        )
        
        self.info_text = self.ax_stats.text(
            0.5, 0.5, '', 
            ha='center', va='center', fontsize=10, 
            family='monospace', color='lightgreen'
        )
        
        # Connect keyboard events
        self.fig.canvas.mpl_connect('key_press_event', self.on_key_press)
        
        print("\n📝 Keyboard Controls:")
        print("   [S] - Start recording")
        print("   [E] - Stop recording and save WAV file")
        print("   [Q] - Quit application")
        print("\n⚙️  Settings:")
        print(f"   Sample Rate: {SAMPLE_RATE} Hz")
        print(f"   Bit Depth: 16-bit signed")
        print(f"   Channels: Mono")
        print(f"   Buffer Size: {WAVEFORM_BUFFER_SIZE} samples")
        print("="*60 + "\n")
        
    def on_key_press(self, event):
        """Handle keyboard shortcuts"""
        key = event.key.lower() if event.key else ''
        
        if key == 'r':
            if not self.is_recording:
                self.start_recording()
        elif key == 'e':
            if self.is_recording:
                self.stop_recording()
        elif key == 'q':
            print("\n👋 Closing application...")
            plt.close('all')
            
    def start_recording(self):
        """Start audio recording"""
        self.is_recording = True
        self.recording_buffer = []
        self.recording_start_time = time.time()
        
        self.status_text.set_text('🔴 RECORDING... | Press [E] to Stop')
        self.status_text.set_bbox(dict(boxstyle='round,pad=0.8', 
                                       facecolor='#c0392b', alpha=0.9, 
                                       edgecolor='white'))
        print("🔴 Recording started...")
        
    def stop_recording(self):
        """Stop recording and save file"""
        self.is_recording = False
        
        if len(self.recording_buffer) < 1000:  # Less than ~62ms
            print("⚠️  Recording too short! (minimum 1000 samples)")
            self.status_text.set_text('⚠️  Recording too short! | Press [S] to try again')
            self.status_text.set_bbox(dict(boxstyle='round,pad=0.8', 
                                           facecolor='#f39c12', alpha=0.9, 
                                           edgecolor='white'))
            return
        
        self.status_text.set_text('💾 Saving recording...')
        self.status_text.set_bbox(dict(boxstyle='round,pad=0.8', 
                                       facecolor='#16a085', alpha=0.9, 
                                       edgecolor='white'))
        self.save_recording()
    
    def save_recording(self):
        """Save recorded audio to WAV file"""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"recording_{timestamp}.wav"
        
        try:
            audio_data = np.array(self.recording_buffer, dtype=np.int16)
            
            with wave.open(filename, 'wb') as wav_file:
                wav_file.setnchannels(1)
                wav_file.setsampwidth(2)
                wav_file.setframerate(SAMPLE_RATE)
                wav_file.writeframes(audio_data.tobytes())
            
            duration = len(self.recording_buffer) / SAMPLE_RATE
            file_size = len(audio_data.tobytes()) / 1024
            
            print(f"\n✅ Recording saved successfully!")
            print(f"   📁 File: {filename}")
            print(f"   ⏱️  Duration: {duration:.2f}s")
            print(f"   🎵 Samples: {len(self.recording_buffer):,}")
            print(f"   💾 Size: {file_size:.1f} KB\n")
            
            self.status_text.set_text(f'✅ Saved: {filename} ({duration:.1f}s) | Press [R] for new recording')
            self.status_text.set_bbox(dict(boxstyle='round,pad=0.8', 
                                           facecolor='#27ae60', alpha=0.9, 
                                           edgecolor='white'))
            
        except Exception as e:
            print(f"❌ Error saving: {e}")
            self.status_text.set_text('❌ Save failed! | Press [R] to try again')
            self.status_text.set_bbox(dict(boxstyle='round,pad=0.8', 
                                           facecolor='#c0392b', alpha=0.9, 
                                           edgecolor='white'))
    
    def parse_binary_data(self):
        """Parse incoming binary audio data"""
        try:
            if self.ser and self.ser.in_waiting > 0:
                # Read available data
                chunk_size = min(self.ser.in_waiting, CHUNK_SIZE * 2)  # Read in chunks
                new_bytes = self.ser.read(chunk_size)
                self.byte_buffer.extend(new_bytes)
                
                # Process complete 16-bit samples
                samples_parsed = 0
                while len(self.byte_buffer) >= 2:
                    sample = struct.unpack('<h', self.byte_buffer[:2])[0]
                    self.byte_buffer = self.byte_buffer[2:]
                    
                    self.waveform_buffer.append(sample)
                    self.samples_received += 1
                    samples_parsed += 1
                    
                    if self.is_recording:
                        self.recording_buffer.append(sample)
                
                return samples_parsed
                
        except Exception as e:
            if "not open" not in str(e):
                print(f"⚠️  Serial read error: {e}")
        return 0
    
    def calculate_statistics(self):
        """Calculate audio statistics"""
        if len(self.waveform_buffer) == 0:
            self.current_amplitude = 0
            self.peak_amplitude = 0
            return
        
        # Use recent samples for statistics
        recent = np.array(list(self.waveform_buffer)[-500:], dtype=np.float32)
        
        if len(recent) > 0:
            # RMS calculation
            self.current_amplitude = int(np.sqrt(np.mean(recent**2)))
            # Peak calculation
            self.peak_amplitude = int(np.max(np.abs(recent)))
        else:
            self.current_amplitude = 0
            self.peak_amplitude = 0
    
    def update_plot(self, frame):
        """Update all plot elements"""
        # Parse new data
        self.parse_binary_data()
        
        # Calculate statistics
        self.calculate_statistics()
        
        # Update waveform
        y_data = list(self.waveform_buffer)
        x_data = range(len(y_data))
        self.line_wave.set_data(x_data, y_data)
        
        # Update amplitude bars
        self.bars[0].set_height(self.current_amplitude)
        self.bars[1].set_height(self.peak_amplitude)
        
        self.bar_labels[0].set_text(f'{self.current_amplitude}')
        self.bar_labels[0].set_position((0, self.current_amplitude + 500))
        self.bar_labels[1].set_text(f'{self.peak_amplitude}')
        self.bar_labels[1].set_position((1, self.peak_amplitude + 500))
        
        # Dynamic bar colors
        rms_percent = (self.current_amplitude / 32768) * 100
        if rms_percent > 80:
            self.bars[0].set_color('#e74c3c')  # Red
        elif rms_percent > 50:
            self.bars[0].set_color('#f39c12')  # Orange
        else:
            self.bars[0].set_color('#2ecc71')  # Green
        
        # Update VU meter
        vu_percent = min((self.current_amplitude / 32768) * 100, 100)
        self.vu_bar[0].set_width(vu_percent)
        
        if vu_percent > 80:
            self.vu_bar[0].set_color('#e74c3c')
        elif vu_percent > 50:
            self.vu_bar[0].set_color('#f39c12')
        else:
            self.vu_bar[0].set_color('#2ecc71')
        
        self.vu_text.set_text(f'{int(vu_percent)}%')
        self.vu_text.set_position((vu_percent/2, 0.5))
        
        # Calculate FPS and sample rate
        self.frame_count += 1
        current_time = time.time()
        elapsed = current_time - self.start_time
        
        if elapsed > 0:
            self.fps = self.frame_count / elapsed
            actual_sample_rate = self.samples_received / elapsed
        else:
            self.fps = 0
            actual_sample_rate = 0
        
        # Recording info
        rec_duration = len(self.recording_buffer) / SAMPLE_RATE if self.is_recording else 0
        rec_size = len(self.recording_buffer) * 2 / 1024 if self.is_recording else 0
        
        # Update info panel
        info_lines = [
            f"Samples Received: {self.samples_received:,}",
            f"Sample Rate: {actual_sample_rate:.0f} Hz  |  Target: {SAMPLE_RATE} Hz",
            f"RMS Amplitude: {self.current_amplitude}  |  Peak: {self.peak_amplitude}",
            f"Display FPS: {self.fps:.1f}  |  Buffer: {len(self.waveform_buffer)}/{WAVEFORM_BUFFER_SIZE}",
        ]
        
        if self.is_recording:
            info_lines.append(f"Recording: {rec_duration:.1f}s  |  {len(self.recording_buffer):,} samples  |  {rec_size:.1f} KB")
        
        self.info_text.set_text('\n'.join(info_lines))
        
        # Update recording status in title
        if self.is_recording:
            self.status_text.set_text(
                f'🔴 RECORDING: {rec_duration:.1f}r ({len(self.recording_buffer):,} samples) | Press [E] to Stop'
            )
        
        return [self.line_wave, *self.bars, *self.bar_labels, self.vu_bar[0], self.vu_text]
    
    def start(self):
        """Start the visualization"""
        # Start animation
        ani = FuncAnimation(
            self.fig, 
            self.update_plot, 
            interval=50,  # 20 FPS
            blit=True, 
            cache_frame_data=False
        )
        
        plt.show()
        
        # Cleanup
        if self.ser and self.ser.is_open:
            self.ser.close()
            print("\n✅ Serial port closed")
        print("👋 Goodbye!\n")

def main():
    try:
        visualizer = AudioVisualizer(SERIAL_PORT, BAUD_RATE)
        visualizer.start()
    except KeyboardInterrupt:
        print("\n\n⚠️  Interrupted by user")
    except Exception as e:
        print(f"\n❌ Fatal error: {e}")
        import traceback
        traceback.print_exc()

if __name__ == "__main__":
    main()