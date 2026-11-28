import ImageGallery from "../components/ImageGallery.jsx";

export default function VendorGalleryPage({ vendorId }) {
  return (
    <div>
      <div className="section-header">
        <div>
          <h3>Produce photo gallery</h3>
          <span className="small-note">Upload fresh stall photos or save image links across sessions.</span>
        </div>
      </div>
      <ImageGallery vendorId={vendorId} />
    </div>
  );
}
