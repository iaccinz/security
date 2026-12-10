import sounddevice as sd
import wave

# Recording settings
DURATION = 5
SAMPLE_RATE = 44100

# Record voice
print("Recording... Speak now!")

audio = sd.rec(
    int(DURATION * SAMPLE_RATE),
    samplerate=SAMPLE_RATE,
    channels=1,
    dtype='int16'
)

sd.wait()

print("Recording finished!")

# Save recording as WAV
with wave.open("sender_voice.wav", "wb") as file:
    file.setnchannels(1)
    file.setsampwidth(2)
    file.setframerate(SAMPLE_RATE)
    file.writeframes(audio.tobytes())

print("Audio saved!")