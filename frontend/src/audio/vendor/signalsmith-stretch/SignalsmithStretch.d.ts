/** The exports of the emscripten module that the engine worklet uses (package v1.3.2). */
export interface SignalsmithModule {
  HEAP8: Int8Array;
  _setBuffers(channels: number, length: number): number;
  _presetDefault(channels: number, sampleRate: number): void;
  _presetCheaper(channels: number, sampleRate: number): void;
  _inputLatency(): number;
  _outputLatency(): number;
  _reset(): void;
  _seek(inputSamples: number, rate: number): void;
  _process(inputSamples: number, outputSamples: number): void;
  _main(): void;
}

declare function SignalsmithStretch(moduleArg?: Record<string, unknown>): Promise<SignalsmithModule>;
export default SignalsmithStretch;
