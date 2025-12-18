from machine import Pin, SPI, SoftI2C
import ssd1306
from _sx126x import *
from sx126x import SX126X
from sx1262 import SX1262
import time
import network
from simple import MQTTClient


SSID = 'NU'
KEY = '1234512345'


MQTT_BROKER = "10.101.9.176"  
CLIENT_ID = "lora_gateway"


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


FREQ_MHZ = 868.1
BW_KHZ = 125.0
SF = 7
CR = 5


latest_temp = 0
latest_hum = 0
packet_count = 0
last_update = 0
mqtt_connected = False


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

def connect_wifi():
    
    wlan = network.WLAN(network.STA_IF)
    if not wlan.isconnected():
        print('Connecting to WiFi...')
        wlan.active(True)
        wlan.connect(SSID, KEY)
        while not wlan.isconnected():
            time.sleep(1)
            pass
    print('Network config:', wlan.ifconfig())
    return True

def connect_mqtt():
    
    global mqtt_connected
    try:
        client = MQTTClient("test", "10.101.9.176", port=1883, user="myuser", password="1")
        client.connect()
        print("Connected to MQTT broker")
        mqtt_connected = True
        return client
    except Exception as e:
        print(f"MQTT connection failed: {e}")
        mqtt_connected = False
        return None

def publish_sensor_data(client, temperature, humidity):
    
    global mqtt_connected
    try:
        if client and mqtt_connected:
            client.publish("room/feeds/temperature", str(temperature))
            client.publish("room/feeds/humidity", str(humidity))
            print(f"MQTT Published - Temp: {temperature}C, Hum: {humidity}%")
            return True
    except Exception as e:
        print(f"MQTT publish error: {e}")
        mqtt_connected = False
    return False

def parse_sensor_data(data_string):
    
    try:
        
        if isinstance(data_string, str) and data_string.startswith("T:") and "H:" in data_string:
            
            parts = data_string.split(" ")
            if len(parts) >= 2:
                temp_str = parts[0]  
                hum_str = parts[1]   
                
                
                temperature = int(temp_str[2:-1])  
                humidity = int(hum_str[2:-1])      
                return temperature, humidity, True
        return 0, 0, False
    except Exception as e:
        print("Parse error:", e)
        return 0, 0, False

def oled_lines(lines):
    
    oled.fill(0)
    for i, txt in enumerate(lines[:6]):
        oled.text(str(txt)[:20], 0, i*10)
    oled.show()


spi = SPI(
    1,
    baudrate=1_000_000,
    sck=Pin(PIN_SCK, Pin.OUT, Pin.PULL_DOWN),
    mosi=Pin(PIN_MOSI, Pin.OUT, Pin.PULL_UP),
    miso=Pin(PIN_MISO, Pin.IN, Pin.PULL_UP),
)
spi.init()

sx = SX1262(spi_bus=1, clk=PIN_SCK, mosi=PIN_MOSI, miso=PIN_MISO, cs=PIN_NSS, irq=PIN_DIO1, rst=PIN_RST_LORA, gpio=PIN_BUSY)

state = sx.begin(freq=FREQ_MHZ, bw=BW_KHZ, sf=SF, cr=CR, syncWord=SX126X_SYNC_WORD_PRIVATE, power=14, currentLimit=60.0, preambleLength=8,  implicit=False, crcOn=True, txIq=False, rxIq=False, tcxoVoltage=1.6, useRegulatorLDO=False, blocking=True)


connect_wifi()
mqtt_client = connect_mqtt()

def cb(events):
    global latest_temp, latest_hum, packet_count, last_update, mqtt_client, mqtt_connected
    
    if events & SX1262.RX_DONE:
        msg, err = sx.recv()
        err_str = SX1262.STATUS[err]
        print('Receive: {}'.format(msg))
        
        try:
            
            if isinstance(msg, (bytes, bytearray)):
                view = msg.decode('utf-8')
            else:
                view = str(msg)
            
            
            temperature, humidity, success = parse_sensor_data(view)
            
            if success:
                latest_temp = temperature
                latest_hum = humidity
                packet_count += 1
                last_update = time.time()
                
                
                mqtt_success = publish_sensor_data(mqtt_client, temperature, humidity)
                
                
                status_lines = [
                    "SENSOR DATA RX",
                    f"Temp: {temperature}C",
                    f"Hum:  {humidity}%",
                    f"Packets: {packet_count}",
                    f"MQTT: {'OK' if mqtt_success else 'FAIL'}",
                    "Waiting..."
                ]
                oled_lines(status_lines)
                print(f"Parsed - Temp: {temperature}C, Hum: {humidity}%")
            else:
                
                if view == "Sensor Error":
                    oled_lines([
                        "RX_DONE",
                        "Sensor Error",
                        "Check transmitter",
                        "connection"
                    ])
                else:
                    oled_lines([
                        "RX_DONE",
                        view[:20],
                        err_str,
                        "Unknown format"
                    ])
                    
        except Exception as e:
            oled_lines([
                "RX_DONE",
                "Decode Error",
                str(e)[:18]
            ])
            print("Decode error:", e)
            
    elif events & SX1262.TX_DONE:
        print('TX done.')

print("LoRa init:", "OK" if state == ERR_NONE else f"ERR {state}")
oled_lines([
    "LoRa RX Gateway",
    f"LoRa: {'OK' if state==ERR_NONE else state}",
    f"WiFi: Connected",
    f"MQTT: {'Connected' if mqtt_connected else 'Failed'}",
    "Waiting for",
    "sensor data..."
])


sx.recv()
sx.setBlockingCallback(False, cb)

dot = 0
last_display_update = 0
last_mqtt_reconnect = 0

while True:
    time.sleep(0.5)
    dot = (dot + 1) % 4
    
    
    current_time = time.time()
    if not mqtt_connected and current_time - last_mqtt_reconnect > 10:
        print("Attempting MQTT reconnection...")
        mqtt_client = connect_mqtt()
        last_mqtt_reconnect = current_time
    
    
    if current_time - last_display_update > 2:
        
        if packet_count > 0:
            time_since_update = int(current_time - last_update)
            oled.fill(0)
            oled.text("LoRa MQTT Gateway", 0, 0)
            oled.text(f"Temp: {latest_temp}C", 0, 15)
            oled.text(f"Hum:  {latest_hum}%", 0, 25)
            oled.text(f"Pkts: {packet_count}", 0, 35)
            oled.text(f"MQTT: {'ON' if mqtt_connected else 'OFF'}", 0, 45)
            oled.text("." * dot + " " * (3 - dot), 110, 0)
            oled.show()
        else:
            oled.fill(0)
            oled.text("LoRa MQTT Gateway", 0, 0)
            oled.text("No data yet", 0, 15)
            oled.text(f"WiFi: Connected", 0, 25)
            oled.text(f"MQTT: {'ON' if mqtt_connected else 'OFF'}", 0, 35)
            oled.text("." * dot + " " * (3 - dot), 110, 0)
            oled.show()
        
        last_display_update = current_time