# create_hello_wav.py
import wave
import numpy as np
import os

# Create recordings directory if it doesn't exist
os.makedirs("recordings", exist_ok=True)

# Create a simple "hello" waveform
sample_rate = 16000
duration = 0.3  # 300ms
t = np.linspace(0, duration, int(sample_rate * duration), False)

# Create a simple vowel-like sound ("ah")
freq = 300  # Fundamental frequency for "ah"
waveform = 0.5 * np.sin(2 * np.pi * freq * t)

# Add some harmonics for more natural sound
for harmonic in [2, 3, 4]:
    waveform += 0.1 * np.sin(2 * np.pi * freq * harmonic * t)

# Fade in and out
fade_samples = int(0.05 * sample_rate)  # 50ms fade
fade_in = np.linspace(0, 1, fade_samples)
fade_out = np.linspace(1, 0, fade_samples)
waveform[:fade_samples] *= fade_in
waveform[-fade_samples:] *= fade_out

# Convert to 16-bit PCM
waveform = (waveform * 32767).astype(np.int16)

# Save as WAV file
with wave.open("recordings/hello.wav", "wb") as wav_file:
    wav_file.setnchannels(1)
    wav_file.setsampwidth(2)
    wav_file.setframerate(sample_rate)
    wav_file.writeframes(waveform.tobytes())

print("✅ Created hello.wav file")
