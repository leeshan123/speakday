class Capture extends AudioWorkletProcessor {
  process(input) {
    const frame = input[0]?.[0]
    if (frame) this.port.postMessage(frame)
    return true
  }
}
registerProcessor('speakday-capture', Capture)
