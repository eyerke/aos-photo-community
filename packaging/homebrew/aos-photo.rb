# Homebrew cask for Studio—Y Photo.
cask "aos-photo" do
  arch arm: "arm64"

  version "1.5.0"
  sha256 "d0f56d85431b196f9b1f4e6220f379b7ef4cfc4d26d55e3bb483e36616e60380"

  url "https://github.com/eyerke/aos-photo-community/releases/download/v#{version}/Studio-Y-Photo-macOS-#{arch}-notarized.dmg"
  name "Studio—Y Photo"
  desc "Local photo editor for culling, editing, and exporting shoots"
  homepage "https://studioy.co/photo"

  livecheck do
    url :url
    strategy :github_latest
  end

  depends_on arch: :arm64
  depends_on macos: :sonoma

  app "Studio—Y Photo.app"

  # Keep libraries, receipts and user settings in Application Support.
  zap trash: [
    "~/Library/Caches/AOS Photo",
    "~/Library/Caches/app.aos.photo",
    "~/Library/HTTPStorages/app.aos.photo",
    "~/Library/Logs/AOS Photo",
    "~/Library/Preferences/app.aos.photo.plist",
    "~/Library/Saved Application State/app.aos.photo.savedState",
    "~/Library/WebKit/app.aos.photo",
  ]

  caveats <<~EOS
    Studio—Y Photo is Apple Silicon only and needs macOS 14 or newer.
    Quit AOS Photo before opening the new app. Both use the same library.
    Agency OS LLC signed this build. Apple notarized the app and disk image.
  EOS
end
