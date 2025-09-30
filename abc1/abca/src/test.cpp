#include <Arduino.h>
#include <driver/i2s.h>
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>

#define SCREEN_WIDTH 128
#define SCREEN_HEIGHT 64
#define OLED_RESET -1
Adafruit_SSD1306 display(SCREEN_WIDTH, SCREEN_HEIGHT, &Wire, OLED_RESET);

#define I2S_SD   12
#define I2S_WS   14
#define I2S_SCK  27
#define I2S_PORT I2S_NUM_0

// Optimized buffer size for smooth visualization
#define BUFFER_LEN 512
int32_t sBuffer[BUFFER_LEN];

// Circular buffer for scrolling waveform display
#define WAVEFORM_BUFFER_SIZE SCREEN_WIDTH
int16_t waveformBuffer[WAVEFORM_BUFFER_SIZE];
int waveformIndex = 0;

// Moving average for amplitude smoothing
#define AVG_SAMPLES 10
int32_t ampHistory[AVG_SAMPLES] = {0};
int ampHistoryIndex = 0;

// Serial output mode: 0=Display data, 1=Binary stream for Python
#define OUTPUT_MODE 1  // Change to 0 for display-only mode

void i2s_install() {
  const i2s_config_t i2s_config = {
    .mode = (i2s_mode_t)(I2S_MODE_MASTER | I2S_MODE_RX),
    .sample_rate = 16000,
    .bits_per_sample = I2S_BITS_PER_SAMPLE_32BIT,
    .channel_format = I2S_CHANNEL_FMT_RIGHT_LEFT,
    .communication_format = I2S_COMM_FORMAT_STAND_I2S,
    .intr_alloc_flags = ESP_INTR_FLAG_LEVEL1,
    .dma_buf_count = 8,
    .dma_buf_len = BUFFER_LEN,
    .use_apll = true,
    .tx_desc_auto_clear = false,
    .fixed_mclk = 0
  };
  
  esp_err_t ret = i2s_driver_install(I2S_PORT, &i2s_config, 0, NULL);
  if (ret != ESP_OK) {
    Serial.printf("I2S driver install failed: %s\n", esp_err_to_name(ret));
    while (1);
  }
  Serial.println("I2S driver installed");
}

void i2s_setpin() {
  const i2s_pin_config_t pin_config = {
    .mck_io_num = I2S_PIN_NO_CHANGE,
    .bck_io_num = I2S_SCK,
    .ws_io_num = I2S_WS,
    .data_out_num = I2S_PIN_NO_CHANGE,
    .data_in_num = I2S_SD
  };
  
  esp_err_t ret = i2s_set_pin(I2S_PORT, &pin_config);
  if (ret != ESP_OK) {
    Serial.printf("I2S pin config failed: %s\n", esp_err_to_name(ret));
    while (1);
  }
  Serial.println("I2S pins configured");
}

void setup() {
  Serial.begin(115200);
  Serial.println("\n=== INMP441 Audio Capture ===");

  // Initialize OLED
  if (!display.begin(SSD1306_SWITCHCAPVCC, 0x3C)) {
    Serial.println("SSD1306 allocation failed!");
    while (1);
  }
  
  display.clearDisplay();
  display.setTextSize(1);
  display.setTextColor(SSD1306_WHITE);
  display.setCursor(0, 0);
  display.println("Audio Capture");
  display.setCursor(0, 10);
  if (OUTPUT_MODE == 1) {
    display.println("Mode: Binary");
    display.println("Streaming to PC");
  } else {
    display.println("Mode: Display");
  }
  display.display();
  delay(1000);

  // Initialize I2S
  i2s_install();
  i2s_setpin();
  i2s_zero_dma_buffer(I2S_PORT);
  i2s_start(I2S_PORT);
  
  // Initialize waveform buffer to center line
  for (int i = 0; i < WAVEFORM_BUFFER_SIZE; i++) {
    waveformBuffer[i] = 0;
  }
  
  Serial.println("Ready! Audio streaming...");
  if (OUTPUT_MODE == 1) {
    Serial.println("STREAM_START");  // Signal to Python that data is coming
  }
}

void loop() {
  size_t bytesRead = 0;
  
  // Read audio data from I2S
  esp_err_t ret = i2s_read(I2S_PORT, sBuffer, sizeof(sBuffer), &bytesRead, portMAX_DELAY);
  
  if (ret != ESP_OK || bytesRead == 0) {
    Serial.printf("I2S read error: %s\n", esp_err_to_name(ret));
    delay(100);
    return;
  }

  int samples = bytesRead / sizeof(int32_t);
  
  // Calculate RMS (Root Mean Square) for amplitude
  int64_t sumSquares = 0;
  int32_t maxSample = 0;
  
  // Process all samples
  for (int i = 0; i < samples; i++) {
    // INMP441 outputs 24-bit left-aligned in 32-bit, so shift right by 8
    int32_t sample24 = sBuffer[i] >> 8;  // Now we have signed 24-bit value
    
    // Convert to 16-bit for transmission and visualization
    int16_t sample16 = sample24 >> 8;
    
    // Clamp to 16-bit range
    sample16 = constrain(sample16, -32768, 32767);
    
    // Send to Python via Serial (Binary mode for efficiency)
    if (OUTPUT_MODE == 1) {
      // Send as binary: START_MARKER + 2 bytes (little-endian)
      Serial.write((uint8_t)(sample16 & 0xFF));        // Low byte
      Serial.write((uint8_t)((sample16 >> 8) & 0xFF)); // High byte
    }
    
    // Accumulate for RMS calculation
    sumSquares += (int64_t)sample16 * sample16;
    
    // Track peak
    int32_t absSample = abs(sample16);
    if (absSample > maxSample) {
      maxSample = absSample;
    }
    
    // Downsample for waveform display on OLED
    if (i % (samples / SCREEN_WIDTH + 1) == 0 && waveformIndex < WAVEFORM_BUFFER_SIZE) {
      waveformBuffer[waveformIndex] = sample16;
      waveformIndex++;
    }
  }
  
  // Reset waveform index for next frame
  if (waveformIndex >= WAVEFORM_BUFFER_SIZE) {
    waveformIndex = 0;
  }
  
  // Calculate RMS amplitude
  int32_t rms = sqrt(sumSquares / samples);
  
  // Apply moving average for smoother amplitude display
  ampHistory[ampHistoryIndex] = rms;
  ampHistoryIndex = (ampHistoryIndex + 1) % AVG_SAMPLES;
  
  int32_t avgAmp = 0;
  for (int i = 0; i < AVG_SAMPLES; i++) {
    avgAmp += ampHistory[i];
  }
  avgAmp /= AVG_SAMPLES;
  
  // Update OLED Display
  display.clearDisplay();
  
  // Draw waveform - scrolling from right to left
  int midY = SCREEN_HEIGHT / 2;
  
  for (int x = 0; x < SCREEN_WIDTH - 1; x++) {
    // Get current and next sample
    int16_t y1Sample = waveformBuffer[x];
    int16_t y2Sample = waveformBuffer[x + 1];
    
    // Scale samples to fit screen (adjustable gain)
    int y1 = midY - (y1Sample * (SCREEN_HEIGHT / 2 - 4)) / 32768;
    int y2 = midY - (y2Sample * (SCREEN_HEIGHT / 2 - 4)) / 32768;
    
    // Constrain to screen bounds
    y1 = constrain(y1, 0, SCREEN_HEIGHT - 1);
    y2 = constrain(y2, 0, SCREEN_HEIGHT - 1);
    
    // Draw line between points for smoother waveform
    display.drawLine(x, y1, x + 1, y2, SSD1306_WHITE);
  }
  
  // Display amplitude bar at top
  int barWidth = map(avgAmp, 0, 10000, 0, SCREEN_WIDTH);
  barWidth = constrain(barWidth, 0, SCREEN_WIDTH);
  display.drawRect(0, 0, SCREEN_WIDTH, 8, SSD1306_WHITE);
  display.fillRect(0, 0, barWidth, 8, SSD1306_WHITE);
  
  // Display numeric values
  display.setTextSize(1);
  display.setCursor(0, 56);
  display.printf("A:%d P:%d", (int)avgAmp, (int)maxSample);
  
  display.display();
  
  // Shift waveform buffer for scrolling effect
  for (int i = 0; i < WAVEFORM_BUFFER_SIZE - 1; i++) {
    waveformBuffer[i] = waveformBuffer[i + 1];
  }
  waveformBuffer[WAVEFORM_BUFFER_SIZE - 1] = 0;
  
  // Send statistics for Python (every 100ms worth of data)
  static unsigned long lastStat = 0;
  if (OUTPUT_MODE == 0 && millis() - lastStat > 100) {
    Serial.printf("RMS: %d, Peak: %d, Samples: %d\n", (int)avgAmp, (int)maxSample, samples);
    lastStat = millis();
  }
}