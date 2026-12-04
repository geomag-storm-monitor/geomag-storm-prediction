# Shared features

- Maintain unambiguous feature definitions for training and inference: units, reference time, windows, boundaries, missing values, and order.
- Do not use information unavailable at prediction time. Treat feature definition changes as model contract changes and version them.
- Check batch and streaming consistency on the same data, including incomplete windows and late events. Document Spark operation limitations.
