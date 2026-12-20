# v0.21 verified scope

- ICBC BC1 (AVX2/FMA/BMI2 runtime dispatch, baseline SSE2 fallback); upstream BC3 stub excluded. Existing candidate gates unchanged. Real CPU LDR FLIP metrics on accepted named color maps <=1024px.
- Paksmith-inspired bounded VT header/dispatch audit; chunk payloads/page tables remain unverified and untouched. Multi-export mip BulkData inventory and byte-exact existing shared serializer validation. No new VT writer or atlas UV reconstruction.
- What Never Was original SHA-256 df9cb181d1e418d74524129eebc30062100eeadc13ff7c45d76818243faa2185. Six targeted groups: 2 changed, 65,536/262,224 ordinary texture bytes saved (24.99%, same two known v0.16 savings), 11.444 s. PAK readback and original hash verified. FLIP means 0.07241 and 0.08279. Both shared groups (108 exports, 175,305,457 bytes) exact no-op round-trip; 52 channel outliers, 51 alpha mismatches, 4 size-capped, 1 unsupported DDS. No atlas savings.
- Metadata audit: 783/783 headers parsed, zero texture exports, 163 groups importing textures; import references are not proof of channel usage.
- Six UE5.0 Retoc format/resolution fixture cases verified (MIT sample metadata, synthetic payloads); encrypted IoStore two runs verified; 57 targeted unit tests, one optional real-IoStore test skipped (separate actual Retoc tests passed).
- GPU/engine launch, full-game v0.21 payload improvement and actual BC-250 VRAM are not measured.
