-- Three more moves: two knee-drive lunges and speed skaters.
insert into public.moves (slug, title, level, summary, body_part, minutes, video_path, sort) values
  ('lunge-knee-drive',         'Reverse Lunge to Knee Drive', 'power', 'Single-leg drive & balance',  'Hips & glutes', 4, 'power/lunge-knee-drive.mp4',         75),
  ('deficit-lunge-knee-drive', 'Deficit Lunge to Knee Drive', 'elite', 'Deep range, explosive drive', 'Hips & glutes', 5, 'elite/deficit-lunge-knee-drive.mp4', 85),
  ('speed-skaters',            'Speed Skaters',               'elite', 'Lateral power & rhythm',      'Hips & glutes', 4, 'elite/speed-skaters.mp4',            95)
on conflict (slug) do nothing;
