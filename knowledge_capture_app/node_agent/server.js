require("dotenv").config();

const mongoose = require("mongoose");
const app = require("./src/app");

const port = Number.parseInt(process.env.PORT || "3000", 10);

function startServer() {
  app.listen(port, () => {
    console.log(`Knowledge API listening on port ${port}`);
  });
}

startServer();

if (!process.env.MONGO_URI) {
  console.warn("MONGO_URI is missing. Running in degraded mode (in-memory fallback).");
} else {
  mongoose
    .connect(process.env.MONGO_URI)
    .then(() => {
      console.log("Connected to MongoDB.");
    })
    .catch((error) => {
      console.error("Failed to connect to MongoDB. Continuing in degraded mode:", error.message);
    });
}
