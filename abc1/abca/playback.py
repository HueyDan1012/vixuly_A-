import wave
import numpy as np
import matplotlib.pyplot as plt
import pyaudio
import time

def play_wav(filename):
    # Mở file wav
    wf = wave.open(filename, 'rb')

    # Lấy thông số
    sample_rate = wf.getframerate()
    channels = wf.getnchannels()
    width = wf.getsampwidth()
    frames_count = wf.getnframes()

    print(f"Phát {filename} | {channels} kênh, {sample_rate} Hz, {frames_count/sample_rate:.2f}s")

    # Đọc toàn bộ dữ liệu (để hiển thị waveform)
    raw = wf.readframes(frames_count)
    wf.rewind()
    data = np.frombuffer(raw, dtype=np.int16)

    # Nếu stereo → lấy kênh đầu
    if channels == 2:
        data = data[::2]

    # Chuẩn bị waveform
    x = np.arange(len(data)) / sample_rate
    fig, ax = plt.subplots()
    ax.plot(x, data, lw=0.5)
    line = ax.axvline(0, color="r")  # con trỏ chạy
    ax.set_xlim(0, len(data)/sample_rate)
    ax.set_ylim(-32768, 32767)
    ax.set_xlabel("Thời gian (s)")
    ax.set_ylabel("Biên độ")
    plt.ion()
    plt.show()

    # Khởi tạo PyAudio
    p = pyaudio.PyAudio()
    stream = p.open(format=p.get_format_from_width(width),
                    channels=channels,
                    rate=sample_rate,
                    output=True)

    # Playback theo từng chunk
    chunk = 1024
    pos = 0
    start_time = time.time()
    while True:
        data_chunk = wf.readframes(chunk)
        if len(data_chunk) == 0:
            break
        stream.write(data_chunk)

        # Cập nhật con trỏ
        elapsed = time.time() - start_time
        pos = int(elapsed * sample_rate)
        line.set_xdata([elapsed])   # FIX: phải là list/array
        plt.pause(0.001)


    # Dọn dẹp
    stream.stop_stream()
    stream.close()
    p.terminate()
    wf.close()

    print("✅ Playback xong")
    plt.ioff()
    plt.show()


# --- chạy thử ---
if __name__ == "__main__":
    play_wav(r"D:\Download\abc1\abca\data\sample.wav")  
