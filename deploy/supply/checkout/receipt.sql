CREATE TABLE "DiyPurchaseReceipt" (
    "storeCode" TEXT NOT NULL,
    "requestId" TEXT NOT NULL,
    "intentHash" TEXT NOT NULL,
    "receipt" TEXT,
    "createdAt" DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY ("storeCode", "requestId")
);
