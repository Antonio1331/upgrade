set -e
npx @tailwindcss/cli -i static/input.css -o public/ui/style.css --minify
cat static/dashboard.css >> public/ui/style.css
