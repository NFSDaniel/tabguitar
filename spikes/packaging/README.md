# Spike A: packaging

Question: do Demucs, Basic Pitch and beat_this run inside a frozen app on a clean Windows with no network?
Answer and measurements: [ADR-0002](../../docs/adr/0002-packaging.md).

1. Make the 10 s input (needs the sync fixture): `python -m uv run --project backend python spikes/packaging/prepare_inputs.py spikes/sync/public/fixture spikes/packaging/input_10s.wav`
2. Build: `python -m uv run --project backend --with pyinstaller pyinstaller spikes/packaging/spike.spec --noconfirm --distpath spikes/packaging/dist --workpath spikes/packaging/build`
3. Assemble (models, input, runner): `python -m uv run --project backend python spikes/packaging/prepare_dist.py`
4. Run `WindowsSandbox.exe spikes\packaging\sandbox.wsb` (edit the two absolute host paths first) and wait for `sandbox_out/DONE.txt`; results are in `sandbox_out/spike_result_run*.json`. Close the Sandbox window afterwards (it locks `dist`).
