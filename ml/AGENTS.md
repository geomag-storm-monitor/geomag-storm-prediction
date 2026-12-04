# Analysis and machine learning

- Separate notebook exploration from reproducible training and evaluation code. Record data sources, time ranges, dependency versions, and experiment parameters.
- Before training, establish and document the target, label source, horizon, and time alignment. Do not assume Kp and Dst are equivalent.
- Split data chronologically, prevent information leakage, and evaluate rare-event performance. Report precision, recall, F1, PR-AUC, and the number of events; select thresholds using validation data.
- Use shared features and test their consistency with streaming. Save model, feature, and data version metadata with the artifact.
- Do not commit large datasets or generated models; document how to reproduce them and any licensing restrictions.
