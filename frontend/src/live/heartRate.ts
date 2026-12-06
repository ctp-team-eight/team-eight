// Reads a Bluetooth heart-rate strap in the browser (Web Bluetooth, Chrome and Edge only).
// Any strap or watch that broadcasts the standard Bluetooth "Heart Rate" service works:
// COOSPO, Polar, Garmin, Wahoo, COROS and others.
//
// Web Bluetooth only runs on https or localhost, and only after a click.

// TypeScript's DOM types don't include Web Bluetooth yet, so these are the parts we use.
interface HeartRateCharacteristic extends EventTarget {
   value?: DataView;
   startNotifications(): Promise<HeartRateCharacteristic>;
}
interface BluetoothDeviceLike extends EventTarget {
   name?: string;
   gatt?: {
      connected: boolean;
      connect(): Promise<{
         getPrimaryService(name: string): Promise<{
            getCharacteristic(name: string): Promise<HeartRateCharacteristic>;
         }>;
      }>;
      disconnect(): void;
   };
}
interface BluetoothLike {
   requestDevice(options: object): Promise<BluetoothDeviceLike>;
}

function bluetooth(): BluetoothLike | undefined {
   return (navigator as Navigator & { bluetooth?: BluetoothLike }).bluetooth;
}

export function bluetoothSupported(): boolean {
   return bluetooth() !== undefined && window.isSecureContext;
}

// Decodes one "Heart Rate Measurement" message, as the Bluetooth standard defines it.
// Byte 0 holds flags. If its lowest bit is 1, the heart rate is 16 bits (bytes 1-2),
// otherwise 8 bits (byte 1). Bits 1-2 say whether the strap feels skin.
// Returns null when there is no usable reading.
export function parseHeartRate(data: DataView): number | null {
   const flags = data.getUint8(0);
   const bpm = flags & 0x01 ? data.getUint16(1, true) : data.getUint8(1);
   const contactSupported = (flags & 0x04) !== 0;
   const contact = (flags & 0x02) !== 0;
   if (contactSupported && !contact) return null; // not on the skin
   if (bpm === 0) return null; // the strap is still searching for a pulse
   return bpm;
}

export type Strap = { name: string; disconnect: () => void };

// Opens Chrome's device picker, connects, and calls onBpm for every reading.
// showAll lists every nearby Bluetooth device, for straps that don't advertise the
// heart-rate service until they're connected.
export async function connectHeartRateStrap(
   onBpm: (bpm: number) => void,
   onDisconnect: () => void,
   showAll = false,
): Promise<Strap> {
   const bt = bluetooth();
   if (!bt) throw new Error("This browser can't use Bluetooth. Use Chrome or Edge on a laptop.");

   const device = await bt.requestDevice(
      showAll
         ? { acceptAllDevices: true, optionalServices: ["heart_rate"] }
         : { filters: [{ services: ["heart_rate"] }] },
   );
   if (!device.gatt) throw new Error("This device can't be connected to.");

   const server = await device.gatt.connect();
   const service = await server.getPrimaryService("heart_rate");
   const measurement = await service.getCharacteristic("heart_rate_measurement");
   measurement.addEventListener("characteristicvaluechanged", () => {
      if (!measurement.value) return;
      const bpm = parseHeartRate(measurement.value);
      if (bpm !== null) onBpm(bpm);
   });
   device.addEventListener("gattserverdisconnected", onDisconnect);
   await measurement.startNotifications();

   return {
      name: device.name || "Heart-rate strap",
      disconnect: () => {
         device.removeEventListener("gattserverdisconnected", onDisconnect);
         if (device.gatt?.connected) device.gatt.disconnect();
      },
   };
}
