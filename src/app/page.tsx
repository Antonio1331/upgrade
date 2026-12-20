import Script from "next/script";
export default function Page() {
  return (
    <>
      <div id="erp">
        <div className="loading">UPGRADE</div>
      </div>
      <Script src="/ui/app.js" strategy="afterInteractive" />
    </>
  );
}
