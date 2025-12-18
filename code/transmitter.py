from machine import Pin, SPI, SoftI2C
import ssd1306
from _sx126x import *
from sx126x import SX126X
from sx1262 import SX1262
import time
import dht  


PIN_NSS = 8
PIN_SCK = 9
PIN_MOSI = 10
PIN_MISO = 11
PIN_RST_LORA = 12
PIN_BUSY = 13
PIN_DIO1 = 14
PIN_SDA = 17
PIN_SCL = 18
OLED_W = 128
OLED_H = 64
PIN_RST_OLED = 21
PIN_VEXT = 36
PIN_DHT11 = 2  


FREQ_MHZ = 868.1
BW_KHZ = 125.0 
SF = 7
CR = 5 


dht_sensor = dht.DHT11(Pin(PIN_DHT11))

sda_pin = Pin(PIN_SDA, Pin.OPEN_DRAIN)
scl_pin = Pin(PIN_SCL, Pin.OPEN_DRAIN)
i2c = SoftI2C(sda=sda_pin, scl=scl_pin, freq=100000)
sda_pin.init(Pin.OPEN_DRAIN, pull=Pin.PULL_UP)
scl_pin.init(Pin.OPEN_DRAIN, pull=Pin.PULL_UP)

vext = Pin(PIN_VEXT, Pin.OUT)
rst_oled = Pin(PIN_RST_OLED, Pin.OUT, value=1)

def _try(level):
    vext.value(level)
    time.sleep_ms(50)
    rst_oled.value(0); time.sleep_ms(5); rst_oled.value(1); time.sleep_ms(20)
    addrs = i2c.scan()
    return addrs

addrs = _try(1)
if not (0x3C in addrs or 0x3D in addrs):
    addrs = _try(0)

if 0x3C in addrs:
    oled_addr = 0x3C
elif 0x3D in addrs:
    oled_addr = 0x3D
else:
    raise OSError("[OLED] Not found on I2C; scan="+str(addrs))

oled = ssd1306.SSD1306_I2C(OLED_W, OLED_H, i2c, addr=oled_addr)
oled.poweron()

devices = i2c.scan()
print("I2C devices found:", devices)

spi = SPI(
    1,
    baudrate=1000000,
    sck=Pin(PIN_SCK, Pin.OUT, Pin.PULL_DOWN),
    mosi=Pin(PIN_MOSI, Pin.OUT, Pin.PULL_UP),
    miso=Pin(PIN_MISO, Pin.IN, Pin.PULL_UP),
)
spi.init()

sx = SX1262(spi_bus=1, clk=PIN_SCK, mosi=PIN_MOSI, miso=PIN_MISO, cs=PIN_NSS, irq=PIN_DIO1, rst=PIN_RST_LORA, gpio=PIN_BUSY)

state = sx.begin(freq=FREQ_MHZ, bw=BW_KHZ, sf=SF, cr=CR, syncWord=SX126X_SYNC_WORD_PRIVATE, power=14, currentLimit=60.0, preambleLength=8, implicit=False, crcOn=True, txIq=False, rxIq=False, tcxoVoltage=1.6, useRegulatorLDO=False, blocking=True)

def read_dht11():
    
    try:
        dht_sensor.measure()
        temp = dht_sensor.temperature()
        hum = dht_sensor.humidity()
        return temp, hum, True
    except Exception as e:
        print("DHT11 read error:", e)
        return 0, 0, False

def oled_lines(lines):
    oled.fill(0)
    for i, txt in enumerate(lines[:6]):
        oled.text(str(txt)[:20], 0, i*10)
    oled.show()

###############################################################################

def cb(events):
    if events & SX1262.RX_DONE:
        msg, err = sx.recv()
        err_str = SX1262.STATUS[err]
        print('Receive: {}'.format(msg))
        try:
            view = msg.decode() if isinstance(msg, (bytes, bytearray)) else str(msg)
        except:
            view = str(msg)
        oled_lines(["RX_DONE", view, err_str])
    elif events & SX1262.TX_DONE:
        print('TX done.')
        oled_lines(["TX_DONE", "Sent sensor data"])

print("LoRa init:", "OK" if state == ERR_NONE else f"ERR {state}")
oled_lines(["LoRa TX node", "Init: OK", "Sending sensor", "data each 10s"])

sx.setBlockingCallback(False, cb)

while True:
    
    temperature, humidity, success = read_dht11()
    
    if success:
        
        sensor_data = f"T:{temperature}C H:{humidity}%"
        message = sensor_data.encode('utf-8')
        
        
        oled_lines(["Sending:", f"Temp: {temperature}C", f"Hum: {humidity}%"])
        
        
        sx.send(message)
        print(f"Sending: {sensor_data}")
    else:
        
        error_msg = "Sensor Error"
        sx.send(error_msg.encode('utf-8'))
        oled_lines(["Sensor Error", "Check connection"])
        print("Failed to read DHT11 sensor")
    
    oled.text("Sending...", 0, 54)
    oled.show()
    time.sleep(10)